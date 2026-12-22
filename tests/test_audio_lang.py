from fastapi.testclient import TestClient

from cast_app.config import Settings
from cast_app.main import create_app
from cast_app.media import parse_audio_langs, pick_stream


def _audio(fid, lang, pref, note, abr, codec="opus"):
    return {
        "format_id": fid, "url": f"https://cdn.example.com/{fid}", "vcodec": "none", "acodec": codec,
        "language": lang, "language_preference": pref, "format_note": note, "abr": abr, "tbr": abr,
        "protocol": "https", "ext": "webm" if codec == "opus" else "m4a",
    }


def multi_dub_info():
    """Modelled on yt-dlp 2026.12 output for a multi-dub YouTube video (original en-US)."""
    auds = [
        _audio("251-0", "ar", -1, "Arabic, medium", 130.3),
        _audio("251-1", "de", -1, "German, medium", 128.3),
        _audio("251-2", "pt", -1, "Portuguese, medium", 132.1),
        _audio("251-3", "en-US", 10, "English (US) original (default), medium", 125.3),
        _audio("251-4", "en-US", -1, "English (US), descriptive, medium", 125.0),
        _audio("140-0", "ar", -1, "Arabic, medium", 129.0, codec="mp4a.40.2"),
        _audio("140-1", "en-US", 10, "English (US) original (default), medium", 129.5, codec="mp4a.40.2"),
    ]
    vid = {"format_id": "137", "url": "https://cdn.example.com/v.mp4", "vcodec": "avc1.640028", "acodec": "none",
           "height": 1080, "width": 1920, "protocol": "https"}
    return {"title": "Multi-dub", "language": "en-US", "formats": [vid] + auds}


def chosen_audio(pick):
    return pick["format_id"].split("+", 1)[1]


def test_original_picks_original_english_over_alphabetical_arabic():
    pick = pick_stream(multi_dub_info())
    assert chosen_audio(pick) == "140-1"
    assert pick["audio_language"] == "en-US"


def test_original_without_info_language_uses_preference_and_note():
    info = multi_dub_info()
    info["language"] = None
    assert chosen_audio(pick_stream(info, audio_lang="original")) == "140-1"


def test_explicit_language_en_matches_en_us():
    assert chosen_audio(pick_stream(multi_dub_info(), audio_lang="en")) == "140-1"


def test_priority_list_pt_en_original():
    pick = pick_stream(multi_dub_info(), audio_lang="pt,en,original")
    assert chosen_audio(pick) == "251-2"
    assert pick["audio_language"] == "pt"


def test_missing_language_falls_through_priority_list():
    pick = pick_stream(multi_dub_info(), audio_lang="ja,en,original")
    assert chosen_audio(pick) == "140-1"


def test_descriptive_track_deprioritized_for_language_match():
    info = multi_dub_info()
    # Descriptive English with a higher bitrate must still lose to the normal English track.
    for f in info["formats"]:
        if f["format_id"] == "251-4":
            f["abr"] = f["tbr"] = 400.0
    assert chosen_audio(pick_stream(info, audio_lang="en")) == "140-1"


def test_dubbed_note_not_treated_as_original():
    info = multi_dub_info()
    for f in info["formats"]:
        if f["format_id"] == "251-2":
            f["format_note"] = "Portuguese dubbed, medium"
            f["language_preference"] = 10  # mislabelled preference must not beat the real original
    assert chosen_audio(pick_stream(info)) == "140-1"


def test_single_audio_track_without_language_still_selected():
    info = {
        "title": "Plain",
        "formats": [
            {"format_id": "137", "url": "https://cdn.example.com/v.mp4", "vcodec": "avc1", "acodec": "none", "height": 1080},
            {"format_id": "140", "url": "https://cdn.example.com/a.m4a", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 128},
        ],
    }
    assert chosen_audio(pick_stream(info)) == "140"


def test_muxed_progressive_variants_respect_audio_language():
    info = {
        "title": "Muxed",
        "language": "en",
        "formats": [
            {"format_id": "18-ar", "url": "https://cdn.example.com/ar.mp4", "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a", "height": 720, "width": 1280, "language": "ar", "language_preference": -1, "protocol": "https"},
            {"format_id": "18-en", "url": "https://cdn.example.com/en.mp4", "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a", "height": 720, "width": 1280, "language": "en", "language_preference": 10, "format_note": "original", "protocol": "https"},
        ],
    }
    assert pick_stream(info)["format_id"] == "18-en"
    assert pick_stream(info, audio_lang="ar")["format_id"] == "18-ar"


def test_parse_audio_langs():
    assert parse_audio_langs(None) == ["original"]
    assert parse_audio_langs("") == ["original"]
    assert parse_audio_langs("PT, en ,original") == ["pt", "en", "original"]
    assert parse_audio_langs("en_US") == ["en-us"]


def test_settings_default_and_env(monkeypatch):
    from cast_app.config import load_settings

    monkeypatch.delenv("CAST_AUDIO_LANG", raising=False)
    assert load_settings().audio_lang == "original"
    monkeypatch.setenv("CAST_AUDIO_LANG", "pt,en,original")
    assert load_settings().audio_lang == "pt,en,original"


def test_play_audio_lang_override_and_default(tmp_path, monkeypatch):
    import json
    import cast_app.main as main_mod

    seen = []
    monkeypatch.setattr(main_mod, "ytdlp_info", lambda url, timeout=60: multi_dub_info())
    real_pick = main_mod.pick_stream

    def spy(info, quality="best", audio_lang="original"):
        seen.append(audio_lang)
        return real_pick(info, quality=quality, audio_lang=audio_lang)

    monkeypatch.setattr(main_mod, "pick_stream", spy)
    cfg = Settings(
        cast_token="tok", public_url="https://cast.example.com", data_dir=str(tmp_path),
        chromecast_mdns=False, audio_lang="original",
        targets_json=json.dumps([{"id": "living_room", "name": "Living Room TV", "host": "192.0.2.10"}]),
    )
    client = TestClient(create_app(settings=cfg), base_url="https://cast.example.com")
    hdr = {"Authorization": "Bearer tok"}

    r = client.post("/play", json={"url": "https://example.com/v", "dry_run": True}, headers=hdr)
    assert r.status_code == 200
    assert r.json()["audio_lang"] == "original"
    assert r.json()["audio_language"] == "en-US"

    r = client.post("/play", json={"url": "https://example.com/v", "dry_run": True, "audio_lang": "pt"}, headers=hdr)
    assert r.status_code == 200
    assert r.json()["audio_lang"] == "pt"
    assert r.json()["audio_language"] == "pt"
    assert seen == ["original", "pt"]

import pytest

from cast_app.errors import CastError
from cast_app.media import extract_url, format_resolution, pick_stream


def test_extract_url_from_shared_text():
    url = extract_url("Check out this launch! https://example.com/watch?v=123.")
    assert url == "https://example.com/watch?v=123"


@pytest.mark.parametrize(
    "bad",
    [
        "http://localhost:8080/video.mp4",
        "http://127.0.0.1/stream.m3u8",
        "http://10.0.0.5/media",
        "http://172.16.0.20/video",
        "http://homeassistant.local:8123/test",
        "no link here",
    ],
)
def test_extract_url_blocks_private_and_invalid(bad):
    with pytest.raises(CastError):
        extract_url(bad)


def test_pick_stream_prefers_live_hls_buffer_and_respects_quality():
    info = {
        "title": "Live Launch",
        "is_live": True,
        "formats": [
            {
                "format_id": "hls-2160",
                "url": "https://cdn.example.com/4k.m3u8",
                "manifest_url": "https://cdn.example.com/master.m3u8",
                "protocol": "m3u8_native",
                "vcodec": "avc1.640033",
                "acodec": "mp4a.40.2",
                "height": 2160,
                "width": 3840,
                "tbr": 16000,
            },
            {
                "format_id": "hls-1080",
                "url": "https://cdn.example.com/1080.m3u8",
                "manifest_url": "https://cdn.example.com/master.m3u8",
                "protocol": "m3u8_native",
                "vcodec": "avc1.640028",
                "acodec": "mp4a.40.2",
                "height": 1080,
                "width": 1920,
                "tbr": 5500,
            },
        ],
    }
    best = pick_stream(info, quality="best")
    assert best["height"] == 2160
    assert best["live_buffer"] is True
    assert format_resolution(best) == "3840x2160 (4K)"

    capped = pick_stream(info, quality="1080p")
    assert capped["height"] == 1080
    assert capped["url"] == "https://cdn.example.com/1080.m3u8"


def test_pick_stream_split_video_audio_remux():
    info = {
        "title": "Split VOD",
        "is_live": False,
        "formats": [
            {"format_id": "137", "url": "https://cdn.example.com/v.mp4", "vcodec": "avc1", "acodec": "none", "height": 1080, "width": 1920},
            {"format_id": "140", "url": "https://cdn.example.com/a.m4a", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 128},
        ],
    }
    pick = pick_stream(info)
    assert pick["remux"] is not None
    assert pick["format_id"] == "137+140"


def test_resolve_media_file_fmp4_headers(tmp_path):
    from cast_app.config import Settings
    from cast_app.media import MediaManager, _playlist_segments

    mid = "a1b2c3d4e5f6g7h8i9j0"
    d = tmp_path / mid
    d.mkdir()
    (d / "init.mp4").write_bytes(b"ftyp")
    (d / "seg0.m4s").write_bytes(b"moof")
    (d / "index.m3u8").write_text("#EXTM3U\n#EXT-X-MAP:URI=\"init.mp4\"\n#EXTINF:2.0,\nseg0.m4s\n#EXTINF:2.0,\nseg1.m4s\n")

    assert _playlist_segments(str(d / "index.m3u8")) == 2
    mm = MediaManager(Settings(media_dir=str(tmp_path)))
    _, ctype_m4s, cache_m4s = mm.resolve_media_file(mid, "seg0.m4s")
    _, ctype_mp4, _ = mm.resolve_media_file(mid, "init.mp4")
    _, ctype_m3u8, cache_m3u8 = mm.resolve_media_file(mid, "index.m3u8")
    assert ctype_m4s == "video/mp4"
    assert ctype_mp4 == "video/mp4"
    assert "max-age=60" in cache_m4s
    assert ctype_m3u8 == "application/vnd.apple.mpegurl"
    assert "no-cache" in cache_m3u8

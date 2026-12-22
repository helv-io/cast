import json
import os

from fastapi.testclient import TestClient

from cast_app.config import Settings
from cast_app.main import create_app
from cast_app.media import LiveEdgePacer, MediaManager, reserve_segments_for


def segs(a, b, dur=2.002):
    return [{"seq": i, "name": f"seg{i}.m4s", "dur": dur} for i in range(a, b + 1)]


def test_initial_holdback_exposes_only_older_segments():
    p = LiveEdgePacer(4)
    start, end = p.update(segs(0, 6), 0.0)  # 7 prefilled, reserve 4
    assert (start, end) == (0, 2)


def test_metronome_advances_during_upstream_stall_using_reserve():
    p = LiveEdgePacer(4)
    p.update(segs(0, 6), 100.0)
    latest = 6
    now = 100.0
    for _ in range(4):
        now += 2.002
        latest += 1
        p.update(segs(0, latest), now)
    before = p.published_end
    # Upstream stalls for 3.8s: no new segments, but the published edge keeps ticking.
    ends = []
    for dt in (1.0, 2.1, 3.8):
        ends.append(p.update(segs(0, latest), now + dt)[1])
    assert ends[-1] > before
    assert ends[-1] <= latest
    assert ends == sorted(ends)
    # Burst of two segments arrives; published end must not jump.
    burst_end = p.update(segs(0, latest + 2), now + 3.9)[1]
    assert burst_end == ends[-1]


def test_long_stall_caps_at_latest_and_resumes_without_burst():
    p = LiveEdgePacer(4)
    p.update(segs(0, 6), 0.0)
    for t in (2.1, 4.1, 6.1, 8.1, 10.1, 12.0):
        end = p.update(segs(0, 6), t)[1]
        assert end <= 6
    assert p.published_end == 6
    # Three segments arrive at once after the stall.
    assert p.update(segs(0, 9), 12.2)[1] <= 7  # at most one cadence step, never the whole burst
    assert p.update(segs(0, 9), 14.3)[1] == 8


def test_media_sequence_is_monotonic_and_window_slides():
    p = LiveEdgePacer(4, window=6)
    seqs = []
    latest = 6
    p.update(segs(0, latest), 0.0)
    for i in range(1, 80):
        t = i * 1.0
        if i % 2 == 0:
            latest += 1
        first = max(0, latest - 29)
        start, end = p.update(segs(first, latest), t)
        assert start <= end <= latest
        assert end - start + 1 <= 6
        seqs.append(start)
    assert seqs == sorted(seqs)
    assert seqs[-1] > seqs[0]


def test_never_exposes_beyond_written_segments():
    p = LiveEdgePacer(2)
    latest = 4
    _, end = p.update(segs(0, latest), 0.0)
    assert end <= latest
    for i in range(1, 30):
        _, end = p.update(segs(0, latest), i * 5.0)
        assert end <= latest


def test_zero_reserve_publishes_latest():
    p = LiveEdgePacer(0)
    assert p.update(segs(0, 5), 0.0)[1] == 5
    assert p.update(segs(0, 9), 0.5)[1] == 9


def test_catch_up_clamp_when_reserve_grows_too_large():
    p = LiveEdgePacer(4, max_extra=6)
    p.update(segs(0, 6), 0.0)
    # Upstream suddenly far ahead while clock barely moved.
    _, end = p.update(segs(0, 30), 0.1)
    assert 30 - end <= 4 + 6


def test_reserve_mapping():
    assert reserve_segments_for(0, 2) == 0
    assert reserve_segments_for(8, 2) == 4
    assert reserve_segments_for(2, 2) == 1
    assert reserve_segments_for(30, 2) == 15
    m = MediaManager(Settings(live_buffer_seconds=8, live_hls_time="2", live_hls_list_size="30"))
    plan = m.live_buffer_plan()
    assert plan == {"seconds": 8, "reserve": 4, "prefill": 7, "list_size": 30}
    plan0 = m.live_buffer_plan(0)
    assert plan0["reserve"] == 0
    plan30 = m.live_buffer_plan(30)
    assert plan30["reserve"] == 15
    assert plan30["list_size"] >= 15 + 20


def _write_live_dir(root, mid, first, last):
    d = root / mid
    d.mkdir()
    (d / "init.mp4").write_bytes(b"\x00" * 64)
    lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-TARGETDURATION:2", f"#EXT-X-MEDIA-SEQUENCE:{first}",
             "#EXT-X-INDEPENDENT-SEGMENTS", '#EXT-X-MAP:URI="init.mp4"']
    for i in range(first, last + 1):
        (d / f"seg{i}.m4s").write_bytes(b"\x01" * 4096)
        lines += ["#EXTINF:2.002000,", f"seg{i}.m4s"]
    (d / "index.m3u8").write_text("\n".join(lines) + "\n")
    return d


def test_paced_playlist_served_for_live_job_only(tmp_path):
    media_dir = tmp_path / "media"
    media_dir.mkdir()
    mid = "a" * 24
    _write_live_dir(media_dir, mid, 10, 16)
    mgr = MediaManager(Settings(media_dir=str(media_dir), live_buffer_seconds=8))
    assert mgr.paced_playlist(mid) is None  # not a live job
    mgr._live_mids[mid] = {"dir": str(media_dir / mid), "pacer": LiveEdgePacer(4), "reserve": 4}
    text = mgr.paced_playlist(mid, now=0.0)
    assert "#EXT-X-MEDIA-SEQUENCE:10" in text
    assert "seg12.m4s" in text
    assert "seg13.m4s" not in text  # held back in reserve
    assert "#EXT-X-MAP:URI=\"init.mp4\"" in text
    assert "#EXT-X-INDEPENDENT-SEGMENTS" in text
    assert "#EXT-X-ENDLIST" not in text


def _client(tmp_path):
    cfg = Settings(
        cast_token="tok",
        public_url="https://cast.example.com",
        data_dir=str(tmp_path),
        media_dir=str(tmp_path / "media"),
        chromecast_mdns=False,
        targets_json=json.dumps([{"id": "living_room", "name": "Living Room TV", "host": "192.0.2.10"}]),
    )
    return TestClient(create_app(settings=cfg), base_url="https://cast.example.com")


def test_settings_requires_auth_and_persists(tmp_path):
    client = _client(tmp_path)
    assert client.get("/settings").status_code == 401
    hdr = {"Authorization": "Bearer tok"}
    r = client.get("/settings", headers=hdr)
    assert r.status_code == 200
    assert r.json()["live_buffer_seconds"] == 8
    assert r.json()["reserve_segments"] == 4

    r = client.post("/settings", json={"live_buffer_seconds": 14}, headers=hdr)
    assert r.status_code == 200
    assert r.json()["live_buffer_seconds"] == 14
    assert r.json()["reserve_segments"] == 7
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["live_buffer_seconds"] == 14

    r = client.patch("/settings", json={"live_buffer_seconds": 0}, headers=hdr)
    assert r.status_code == 200
    assert r.json()["reserve_segments"] == 0

    assert client.post("/settings", json={"live_buffer_seconds": 44}, headers=hdr).status_code == 400
    assert client.post("/settings", json={}, headers=hdr).status_code == 400

    # A fresh app reads the persisted value.
    client2 = _client(tmp_path)
    assert client2.get("/settings", headers=hdr).json()["live_buffer_seconds"] == 0


def test_play_dry_run_uses_saved_buffer_and_request_override(tmp_path, monkeypatch):
    import cast_app.main as main_mod

    monkeypatch.setattr(main_mod, "ytdlp_info", lambda url, timeout=60: {"title": "Live"})
    monkeypatch.setattr(main_mod, "pick_stream", lambda info, quality="best", audio_lang="original": {
        "url": "https://cdn.example.com/live.m3u8", "content_type": "application/x-mpegURL",
        "stream_type": "LIVE", "live": True, "live_buffer": True, "title": "Live",
    })
    client = _client(tmp_path)
    hdr = {"Authorization": "Bearer tok"}
    client.post("/settings", json={"live_buffer_seconds": 12}, headers=hdr)
    r = client.post("/play", json={"url": "https://example.com/live", "target": "Living Room TV", "dry_run": True}, headers=hdr)
    assert r.status_code == 200
    assert r.json()["live_buffer_seconds"] == 12
    r = client.post("/play", json={"url": "https://example.com/live", "target": "Living Room TV", "dry_run": True, "live_buffer_seconds": 4}, headers=hdr)
    assert r.status_code == 200
    assert r.json()["live_buffer_seconds"] == 4
    # Override does not change the saved setting.
    assert client.get("/settings", headers=hdr).json()["live_buffer_seconds"] == 12


def test_dashboard_shows_live_buffer_slider(tmp_path):
    client = _client(tmp_path)
    client.post("/admin/login", data={"token": "tok"})
    r = client.get("/")
    assert r.status_code == 200
    assert 'id="live-buffer"' in r.text
    assert "Live buffer" in r.text
    assert 'value="8"' in r.text

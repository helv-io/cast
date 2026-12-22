import os
import shutil
import subprocess

import pytest

from cast_app.config import Settings
from cast_app.errors import CastError
from cast_app.media import MediaManager, _playlist_segments, _real_segments_on_disk

FFMPEG = shutil.which("ffmpeg")


@pytest.fixture
def http_sources(sources):
    """Serve the generated files over HTTP, like the real HLS/CDN inputs."""
    import functools
    import http.server
    import threading

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=sources["root"])
    handler.log_message = lambda *a, **k: None  # type: ignore[attr-defined]
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        yield {
            "ts": f"http://127.0.0.1:{port}/hls_ts/index.m3u8",
            "mp4": f"http://127.0.0.1:{port}/hls_mp4/index.m3u8",
            "mp4_file": f"http://127.0.0.1:{port}/in.mp4",
        }
    finally:
        srv.shutdown()
        srv.server_close()

needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg not installed")


def _run(args):
    subprocess.run(args, check=True, capture_output=True)


@pytest.fixture
def sources(tmp_path):
    ts = tmp_path / "in.ts"
    mp4 = tmp_path / "in.mp4"
    base = ["ffmpeg", "-nostdin", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc=duration=16:size=320x180:rate=30",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=16",
            "-c:v", "libx264", "-preset", "ultrafast", "-g", "60", "-c:a", "aac"]
    _run(base + ["-f", "mpegts", str(ts)])
    _run(base + [str(mp4)])
    # Package both as HLS playlists, like the real live/VOD inputs (seg_max_retry is an HLS demuxer option).
    hls_ts = tmp_path / "hls_ts"
    hls_mp4 = tmp_path / "hls_mp4"
    hls_ts.mkdir()
    hls_mp4.mkdir()
    _run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(ts), "-c", "copy", "-f", "hls", "-hls_time", "2",
          "-hls_playlist_type", "vod", "-hls_segment_filename", str(hls_ts / "s%d.ts"), str(hls_ts / "index.m3u8")])
    _run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(mp4), "-c", "copy", "-f", "hls", "-hls_time", "2",
          "-hls_playlist_type", "vod", "-hls_segment_type", "fmp4", "-hls_segment_filename", str(hls_mp4 / "s%d.m4s"),
          str(hls_mp4 / "index.m3u8")])
    return {"ts": str(ts), "mp4": str(mp4), "root": str(tmp_path)}


def _manager(tmp_path):
    return MediaManager(Settings(
        public_url="https://cast.example.com",
        media_dir=str(tmp_path / "media"),
        live_prefill_segments=6,
        live_prefill_timeout=30,
    ))


@needs_ffmpeg
def test_live_buffer_mpegts_adts_aac_to_fmp4(tmp_path, http_sources):
    mm = _manager(tmp_path)
    url, info = mm.start_live_buffer("t1", "Living Room TV", {"url": http_sources["ts"], "title": "TS"})
    job = info["job"]
    try:
        assert info["segments"] >= 6
        d = tmp_path / "media" / job["mid"]
        assert (d / "init.mp4").stat().st_size > 0
        segs = sorted(p for p in os.listdir(d) if p.endswith(".m4s"))
        assert len(segs) >= 6
        assert all((d / p).stat().st_size > 1024 for p in segs)
        assert "aac_adtstoasc" in job["proc"].args
        playlist = (d / "index.m3u8").read_text()
        assert "#EXT-X-MAP:URI=\"init.mp4\"" in playlist
        # Decode the buffered output to confirm the audio survived the ADTS -> ASC conversion.
        probe = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", str(d / "index.m3u8"), "-f", "null", "-"],
            capture_output=True, text=True,
        )
        assert probe.returncode == 0, probe.stderr
        assert "Malformed AAC" not in probe.stderr
    finally:
        mm._stop_job(job)


@needs_ffmpeg
def test_live_buffer_mp4_asc_aac_still_works_with_bsf(tmp_path, http_sources):
    mm = _manager(tmp_path)
    _, info = mm.start_live_buffer("t2", "Bedroom TV", {"url": http_sources["mp4"], "title": "MP4"})
    try:
        assert info["segments"] >= 6
    finally:
        mm._stop_job(info["job"])


@needs_ffmpeg
def test_remux_split_mp4_audio_with_bsf(tmp_path, http_sources):
    mm = _manager(tmp_path)
    pick = {"title": "Split", "remux": {"video": http_sources["mp4_file"], "audio": http_sources["mp4_file"], "video_headers": {}, "audio_headers": {}}}
    url, job = mm.start_remux("t3", "Office Display", pick)
    try:
        assert url.endswith("/index.m3u8")
        assert "aac_adtstoasc" in job["proc"].args
        d = tmp_path / "media" / job["mid"]
        assert (d / "init.mp4").stat().st_size > 0
    finally:
        mm._stop_job(job)


@needs_ffmpeg
def test_live_buffer_fails_fast_when_ffmpeg_dies(tmp_path):
    mm = _manager(tmp_path)
    with pytest.raises(CastError) as exc:
        mm.start_live_buffer("t4", "Patio Projector", {"url": "http://127.0.0.1:9/missing.ts", "title": "bad"})
    assert exc.value.code == "buffer_failed"
    media_dir = tmp_path / "media"
    leftovers = [n for n in os.listdir(media_dir)] if media_dir.exists() else []
    assert leftovers == []
    assert mm._procs == {}


def test_zero_duration_segments_are_not_counted(tmp_path):
    d = tmp_path / "buf"
    d.mkdir()
    (d / "seg0.m4s").write_bytes(b"x" * 24)
    (d / "index.m3u8").write_text(
        '#EXTM3U\n#EXT-X-MAP:URI="init.mp4"\n#EXTINF:0.233333,\nseg0.m4s\n'
        '#EXTINF:0.000000,\nseg1.m4s\n#EXTINF:2.000000,\nseg2.m4s\n#EXT-X-ENDLIST\n'
    )
    (d / "seg2.m4s").write_bytes(b"y" * 5000)
    assert _playlist_segments(str(d / "index.m3u8")) == 1
    assert _real_segments_on_disk(str(d), str(d / "index.m3u8")) == 1

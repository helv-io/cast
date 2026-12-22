import json

from fastapi.testclient import TestClient

from cast_app.bufferwatch import BufferingDetector, next_buffer_seconds
from cast_app.config import Settings
from cast_app.main import RuntimeSettings, create_app

AUTH = {"Authorization": "Bearer test-token-123"}


def _feed(det, seq, start=0.0, step=0.2):
    """Feed (state, seconds) runs sampled every step. Return detection times."""
    hits = []
    t = start
    for state, secs in seq:
        end = t + secs
        while t < end - 1e-9:
            if det.observe(state, t):
                hits.append(round(t, 2))
            t += step
    return hits


def test_startup_buffering_is_ignored():
    det = BufferingDetector()
    assert _feed(det, [("buffering", 6), ("playing", 60)]) == []


def test_startup_flicker_within_grace_is_ignored():
    det = BufferingDetector(startup_grace=20)
    seq = [("buffering", 3)]
    for _ in range(6):
        seq += [("playing", 0.5), ("buffering", 2.5)]
    seq += [("playing", 60)]
    assert _feed(det, seq) == []


def test_repeated_buffering_after_grace_is_detected_once_per_cooldown():
    det = BufferingDetector(startup_grace=20, window=15, threshold=3, cooldown=45)
    seq = [("buffering", 3), ("playing", 20)]
    for _ in range(40):  # about 120s of play 0.5s / buffer 2.5s
        seq += [("playing", 0.5), ("buffering", 2.5)]
    hits = _feed(det, seq)
    assert len(hits) >= 2
    assert all(h >= 20 for h in hits)
    gaps = [b - a for a, b in zip(hits, hits[1:])]
    assert all(g >= 45 for g in gaps)


def test_isolated_stalls_do_not_trigger():
    det = BufferingDetector()
    seq = [("playing", 30)]
    for _ in range(4):
        seq += [("buffering", 2), ("playing", 30)]
    assert _feed(det, seq) == []


def test_pause_does_not_count_as_buffering():
    det = BufferingDetector()
    seq = [("playing", 30)]
    for _ in range(6):
        seq += [("paused", 3), ("playing", 5)]
    assert _feed(det, seq) == []


def test_next_buffer_steps_by_two_and_caps_at_30():
    assert next_buffer_seconds(2) == 4
    assert next_buffer_seconds(28) == 30
    assert next_buffer_seconds(30) == 30


def test_target_buffer_persisted_and_never_below_global(tmp_path):
    rt = RuntimeSettings(str(tmp_path), 8)
    rt.set_live_buffer_seconds(2)
    assert rt.effective_live_buffer_seconds("media_player.display_a", 2) == 2
    rt.set_target_live_buffer_seconds("media_player.display_a", 6)
    again = RuntimeSettings(str(tmp_path), 8)
    assert again.target_live_buffer_seconds() == {"media_player.display_a": 6}
    assert again.effective_live_buffer_seconds("media_player.display_a", 2) == 6
    assert again.effective_live_buffer_seconds("media_player.display_b", 2) == 2
    assert again.live_buffer_seconds() == 2  # global slider untouched
    again.set_live_buffer_seconds(10)
    assert again.effective_live_buffer_seconds("media_player.display_a", 10) == 10
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["target_live_buffer_seconds"]["media_player.display_a"] == 6


def test_settings_and_dashboard_expose_target_live_buffer(tmp_path):
    cfg = Settings(
        cast_token="test-token-123",
        public_url="https://cast.example.com",
        backend="auto",
        data_dir=str(tmp_path),
        media_dir=str(tmp_path / "media"),
        chromecast_mdns=False,
        targets_json=json.dumps([{"id": "living_room", "name": "Living Room TV", "host": "192.0.2.10"}]),
    )
    rt = RuntimeSettings(str(tmp_path), 8)
    rt.set_live_buffer_seconds(2)
    rt.set_target_live_buffer_seconds("living_room", 6)
    client = TestClient(create_app(settings=cfg), base_url="https://cast.example.com")
    r = client.get("/settings", headers=AUTH)
    assert r.json()["target_live_buffer_seconds"] == {"living_room": 6}
    assert r.json()["live_buffer_seconds"] == 2
    client.post("/admin/login", data={"token": "test-token-123"})
    html = client.get("/").text
    assert "<th>Live buffer</th>" in html
    assert "6s <span" in html
    assert "auto</span>" in html

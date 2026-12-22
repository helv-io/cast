import json
import time

from fastapi.testclient import TestClient

from cast_app.config import Settings
from cast_app.main import RuntimeSettings, _lower_tier, _model_initial_cap, create_app
from cast_app.media import MediaManager
from cast_app.web import _semver_newer

AUTH = {"Authorization": "Bearer test-token-123"}


def _client(tmp_path):
    cfg = Settings(
        cast_token="test-token-123",
        public_url="https://cast.example.com",
        backend="auto",
        data_dir=str(tmp_path),
        media_dir=str(tmp_path / "media"),
        chromecast_mdns=False,
        targets_json=json.dumps([{"id": "living_room", "name": "Living Room TV", "host": "192.0.2.10"}]),
    )
    return TestClient(create_app(settings=cfg), base_url="https://cast.example.com")


def test_settings_resolution_roundtrip(tmp_path):
    client = _client(tmp_path)
    r = client.get("/settings", headers=AUTH)
    assert r.status_code == 200
    assert r.json()["target_max_resolution"] == {}
    assert r.json()["learned_max_resolution"] == {}

    r = client.patch("/settings", headers=AUTH, json={"target_max_resolution": {"living_room": "1080p"}})
    assert r.status_code == 200
    assert r.json()["target_max_resolution"]["living_room"] == "1080p"
    assert r.json()["live_buffer_seconds"] >= 0

    bad = client.patch("/settings", headers=AUTH, json={"target_max_resolution": {"living_room": "8k"}})
    assert bad.status_code == 400

    rt = RuntimeSettings(str(tmp_path), 8)
    rt.set_learned_max_resolution("living_room", "720p")
    assert rt.learned_max_resolution()["living_room"] == "720p"
    rt.set_target_max_resolution({"living_room": "auto"})
    assert "living_room" not in rt.target_max_resolution()
    assert "living_room" not in rt.learned_max_resolution()


def test_model_caps_and_tiers():
    assert _model_initial_cap("Google Nest Hub") == "1080p"
    assert _model_initial_cap("Chromecast") == "1080p"
    assert _model_initial_cap("Chromecast Ultra") is None
    assert _model_initial_cap("Chromecast with Google TV") is None
    assert _model_initial_cap("Smart TV Pro") is None
    assert _lower_tier("2160p") == "1080p"
    assert _lower_tier("1080p") == "720p"
    assert _lower_tier("720p") is None


def test_semver_indicator():
    assert _semver_newer("1.0.6", "1.0.5")
    assert _semver_newer("v1.1.0", "1.0.5")
    assert not _semver_newer("1.0.5", "1.0.5")
    assert not _semver_newer("1.0.4", "1.0.5")


def test_replaced_media_stays_available_during_grace(tmp_path):
    cfg = Settings(
        cast_token="t",
        public_url="https://cast.example.com",
        data_dir=str(tmp_path),
        media_dir=str(tmp_path / "media"),
    )
    mm = MediaManager(cfg)
    mid = "abcdefghijklmnop"
    d = tmp_path / "media" / mid
    d.mkdir(parents=True)
    (d / "index.m3u8").write_text("#EXTM3U\n")
    mm._jobs["tv"] = {"mid": mid, "proc": None}
    assert mm.stop_target_job("tv", retire=True)
    assert (d / "index.m3u8").exists()
    assert mm.resolve_media_file(mid, "index.m3u8") is not None
    mm._retired[mid] = time.time() - 1
    mm.cleanup_media()
    assert not d.exists()


def test_dashboard_has_resolution_select_and_version_link(tmp_path):
    client = _client(tmp_path)
    client.post("/admin/login", data={"token": "test-token-123"})
    html = client.get("/").text
    assert 'data-res="living_room"' in html
    assert "Auto (Max)" in html
    assert 'href="https://github.com/helv-io/cast"' in html
    assert "Disconnect OAuth" not in html

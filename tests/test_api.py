import json

from fastapi.testclient import TestClient

from cast_app.config import Settings
from cast_app.main import create_app


def _make_client(tmp_path):
    cfg = Settings(
        cast_token="test-token-123",
        public_url="https://cast.example.com",
        backend="auto",
        data_dir=str(tmp_path),
        chromecast_mdns=False,
        targets_json=json.dumps([
            {"id": "living_room", "name": "Living Room TV", "host": "192.0.2.10"},
            {"id": "bedroom", "name": "Bedroom TV", "host": "192.0.2.11"},
            {"id": "office", "name": "Office Display", "host": "192.0.2.12"},
            {"id": "patio", "name": "Patio Projector", "host": "192.0.2.13"},
        ]),
    )
    app = create_app(settings=cfg)
    return TestClient(app, base_url="https://cast.example.com")


def test_healthz_and_auth_enforcement(tmp_path):
    client = _make_client(tmp_path)
    r = client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["backend"] == "chromecast"
    assert body["targets_count"] == 4

    assert client.get("/tvs").status_code == 401
    assert client.get("/targets").status_code == 401
    assert client.post("/play", json={"url": "https://example.com/video"}).status_code == 401

    auth = {"Authorization": "Bearer test-token-123"}
    tvs = client.get("/tvs", headers=auth)
    assert tvs.status_code == 200
    data = tvs.json()
    assert data["ok"] is True
    assert data["names"] == ["Bedroom TV", "Living Room TV", "Office Display", "Patio Projector"]
    assert len(data["targets"]) == 4


def test_admin_login_cookie_and_dashboard(tmp_path):
    client = _make_client(tmp_path)
    assert "Sign in" in client.get("/").text
    bad = client.post("/admin/login", data={"token": "wrong"})
    assert bad.status_code == 401

    ok = client.post("/admin/login", data={"token": "test-token-123"}, follow_redirects=False)
    assert ok.status_code == 303
    assert "cast_session=" in ok.headers.get("set-cookie", "")

    dash = client.get("/")
    assert dash.status_code == 200
    assert "Discovered Targets (4)" in dash.text
    assert "Sign in with Home Assistant" in dash.text


def test_oauth_login_requires_auth_and_sets_state_cookie(tmp_path):
    client = _make_client(tmp_path)
    unauth = client.get("/auth/login?ha_url=http://homeassistant.local:8123", follow_redirects=False)
    assert unauth.status_code == 303
    assert unauth.headers["location"] == "/"

    client.post("/admin/login", data={"token": "test-token-123"}, follow_redirects=False)
    login = client.get("/auth/login?ha_url=http://homeassistant.local:8123", follow_redirects=False)
    assert login.status_code == 302
    assert login.headers["location"].startswith("http://homeassistant.local:8123/auth/authorize?")
    assert "cast_oauth_state=" in login.headers.get("set-cookie", "")

    # Mismatched CSRF state must be rejected cleanly
    bad_cb = client.get("/auth/callback?code=abc&state=wrong-state", follow_redirects=False)
    assert bad_cb.status_code == 303
    assert bad_cb.headers["location"] == "/?notice=ha_oauth_error"

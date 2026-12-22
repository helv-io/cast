import json

from fastapi.testclient import TestClient

from cast_app.config import Settings
from cast_app.main import create_app


def _client(tmp_path):
    cfg = Settings(
        cast_token="test-token-123",
        public_url="https://cast.example.com",
        backend="auto",
        data_dir=str(tmp_path),
        chromecast_mdns=False,
        targets_json=json.dumps([
            {"id": "living_room", "name": "Living Room TV", "host": "192.0.2.10"},
            {"id": "bedroom", "name": "Bedroom TV", "host": "192.0.2.11"},
        ]),
    )
    return TestClient(create_app(settings=cfg), base_url="https://cast.example.com")


def _login(client):
    r = client.post("/admin/login", data={"token": "test-token-123"}, follow_redirects=False)
    assert r.status_code == 303


def test_manifest_and_icons(tmp_path):
    client = _client(tmp_path)
    r = client.get("/manifest.webmanifest")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/manifest+json")
    m = r.json()
    assert m["name"] == "Cast to TV"
    assert m["display"] == "standalone"
    assert m["start_url"] == "/"
    sizes = {(i["sizes"], i["purpose"]) for i in m["icons"]}
    assert ("192x192", "any") in sizes and ("512x512", "any") in sizes
    st = m["share_target"]
    assert st["action"] == "/share" and st["method"] == "GET"
    assert st["params"] == {"title": "title", "text": "text", "url": "url"}
    for icon in m["icons"]:
        ir = client.get(icon["src"])
        assert ir.status_code == 200
        assert ir.headers["content-type"] == "image/png"
        assert ir.content.startswith(b"\x89PNG")
    assert client.get("/icons/nope.png").status_code == 404
    assert 'rel="manifest"' in client.get("/").text


def test_share_requires_login_and_preserves_link(tmp_path):
    client = _client(tmp_path)
    r = client.get("/share", params={"text": "Watch https://youtu.be/abc123 now", "title": "Clip"})
    assert r.status_code == 200
    assert 'name="next"' in r.text
    assert "/share?title=Clip&amp;text=Watch+https%3A%2F%2Fyoutu.be%2Fabc123+now" in r.text

    r = client.post(
        "/admin/login",
        data={"token": "test-token-123", "next": "/share?title=Clip&text=Watch+https%3A%2F%2Fyoutu.be%2Fabc123+now"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"] == "/share?title=Clip&text=Watch+https%3A%2F%2Fyoutu.be%2Fabc123+now"

    r = client.get(r.headers["location"])
    assert r.status_code == 200
    assert "https://youtu.be/abc123" in r.text
    assert "/tvs" in r.text and "/play" in r.text


def test_login_next_rejects_other_destinations(tmp_path):
    client = _client(tmp_path)
    for bad in ("https://evil.example", "//evil.example", "/admin", "/sharex", "/share/../x"):
        r = client.post("/admin/login", data={"token": "test-token-123", "next": bad}, follow_redirects=False)
        assert r.headers["location"] == "/", bad
    r = client.post("/admin/login", data={"token": "wrong", "next": "/share?url=https%3A%2F%2Fx.com%2Fa"}, follow_redirects=False)
    assert r.status_code == 401
    assert 'value="/share?url=https%3A%2F%2Fx.com%2Fa"' in r.text


def test_share_extracts_link_from_url_text_or_title(tmp_path):
    client = _client(tmp_path)
    _login(client)
    for params in (
        {"url": "https://x.com/user/status/1"},
        {"text": "Check this https://x.com/user/status/1"},
        {"title": "https://x.com/user/status/1"},
    ):
        r = client.get("/share", params=params)
        assert r.status_code == 200
        assert 'const shareUrl = "https://x.com/user/status/1";' in r.text

    r = client.get("/share", params={"text": "no link here"})
    assert "No link found" in r.text
    assert 'id="share-list"' not in r.text

    r = client.get("/share", params={"text": "</script><script>alert(1)</script> https://x.com/a"})
    assert "<script>alert(1)" not in r.text

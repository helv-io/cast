import logging

from fastapi.testclient import TestClient

from cast_app.logbuf import BUFFER, LogBuffer, redact
from cast_app.main import SESSION_COOKIE, _sign_value, create_app

TOKEN = "test-cast-token"


def _client(monkeypatch, tmp_path):
    monkeypatch.setenv("CAST_TOKEN", TOKEN)
    monkeypatch.setenv("CAST_DATA_DIR", str(tmp_path))
    app = create_app()
    return TestClient(app)


def _login(client):
    client.cookies.set(SESSION_COOKIE, _sign_value(TOKEN, {"admin": True, "exp": 4102444800}))


def test_redact_secrets():
    samples = {
        "GET /auth/callback?code=abc123XYZ&state=s1 HTTP/1.1": "abc123XYZ",
        "Authorization: Bearer abc.def.ghi": "abc.def.ghi",
        "refresh_token=rrr111 access_token: aaa222": "rrr111",
        "password=hunter2": "hunter2",
        '{"access_token": "zzz999"}': "zzz999",
        "token eyJhbGciOiJIUzI1NiJ9.eyJpc3MiOiJoYSJ9.sigsigsig": "eyJpc3MiOiJoYSJ9",
        "x-cast-token: sekrit": "sekrit",
    }
    for text, secret in samples.items():
        out = redact(text)
        assert secret not in out, (text, out)
        assert "[redacted]" in out
    assert "aaa222" not in redact("refresh_token=rrr111 access_token: aaa222")
    assert redact("ffmpeg[tv/1234]: Non-monotonous DTS") == "ffmpeg[tv/1234]: Non-monotonous DTS"


def test_buffer_is_bounded_and_timestamped():
    buf = LogBuffer(maxlen=5)
    lg = logging.getLogger("cast.test.bounded")
    lg.addHandler(buf)
    lg.setLevel(logging.DEBUG)
    try:
        for i in range(8):
            lg.warning("line %d", i)
    finally:
        lg.removeHandler(buf)
    data = buf.since(0)
    assert len(data["entries"]) == 5
    assert data["entries"][0]["message"] == "line 3"
    assert data["capacity"] == 5
    e = data["entries"][-1]
    assert e["level"] == "WARNING"
    assert e["time"].endswith(("EST", "EDT"))
    assert buf.since(e["seq"])["entries"] == []


def test_logs_require_auth(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    assert client.get("/api/logs").status_code == 401
    page = client.get("/logs")
    assert page.status_code == 200
    assert "CAST_TOKEN" in page.text and "Live logs</h2>" not in page.text
    assert 'name="next" value="/logs"' in page.text


def test_logs_page_and_api(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _login(client)
    page = client.get("/logs")
    assert page.status_code == 200
    for needle in ("Live logs", "log-search", "log-logger", "log-pause", "log-autoscroll", "log-clear", "log-copy", "log-download", 'href="/"'):
        assert needle in page.text, needle
    assert 'href="/logs"' in client.get("/").text
    logging.getLogger("cast.media").warning("ffmpeg[tv/abcd1234]: test warning")
    res = client.get("/api/logs", params={"after": 0})
    assert res.status_code == 200
    data = res.json()
    msgs = [e["message"] for e in data["entries"]]
    assert any("ffmpeg[tv/abcd1234]: test warning" in m for m in msgs)
    assert any(e["logger"] == "cast.media" for e in data["entries"])
    bearer = client.get("/api/logs", headers={"Authorization": f"Bearer {TOKEN}"})
    assert bearer.status_code == 200


def test_request_logs_captured_and_redacted(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    before = BUFFER.since(0)["last_seq"]
    client.get("/auth/callback?code=SUPERSECRETCODE&state=zz")
    client.get("/tvs?token=QUERYSECRET")
    entries = BUFFER.since(before)["entries"]
    access = [e for e in entries if e["logger"] == "cast.requests"]
    assert access, entries
    joined = "\n".join(e["message"] for e in entries)
    assert "/auth/callback" in joined
    assert "SUPERSECRETCODE" not in joined
    assert "QUERYSECRET" not in joined

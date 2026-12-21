import json
import os
import stat
import time

import httpx
import pytest

from cast_app.backends.base import Target, match_target
from cast_app.backends.homeassistant import HomeAssistantBackend
from cast_app.config import Settings
from cast_app.errors import CastError


def _make_backend(tmp_path, handler, **overrides):
    cfg = Settings(
        cast_token="secret",
        public_url="https://cast.example.com",
        data_dir=str(tmp_path),
        ha_url="http://homeassistant.local:8123",
        ha_token=overrides.pop("ha_token", "llat-token"),
        **overrides,
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return HomeAssistantBackend(cfg, client=client)


def test_ha_label_discovery_and_matching(tmp_path):
    states = [
        {"entity_id": "media_player.living_room_tv", "state": "idle", "attributes": {"friendly_name": "Living Room TV", "supported_features": 152463}},
        {"entity_id": "media_player.bedroom_tv", "state": "off", "attributes": {"friendly_name": "Bedroom TV", "supported_features": 152463}},
        {"entity_id": "media_player.office_speaker", "state": "idle", "attributes": {"friendly_name": "Office Speaker", "supported_features": 152463}},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/states":
            return httpx.Response(200, json=states)
        if request.url.path == "/api/template":
            return httpx.Response(200, text=json.dumps(["media_player.living_room_tv", "media_player.bedroom_tv"]))
        return httpx.Response(404)

    backend = _make_backend(tmp_path, handler, ha_target_label="cast_target")
    targets = backend.list_targets()
    assert [t.name for t in targets] == ["Bedroom TV", "Living Room TV"]

    assert match_target(targets, "Living Room TV").id == "media_player.living_room_tv"
    assert match_target(targets, "media_player.bedroom_tv").id == "media_player.bedroom_tv"
    assert match_target(targets, "living-room-tv").id == "media_player.living_room_tv"
    assert match_target(targets, "bedroom").id == "media_player.bedroom_tv"

    with pytest.raises(CastError):
        match_target(targets, "nonexistent")


def test_ha_fallback_discovers_play_media_entities_when_label_empty(tmp_path):
    states = [
        {"entity_id": "media_player.living_room_tv", "state": "idle", "attributes": {"friendly_name": "Living Room TV", "supported_features": 512}},
        {"entity_id": "media_player.sound_machine", "state": "idle", "attributes": {"friendly_name": "Sound Machine", "supported_features": 16}},
        {"entity_id": "media_player.offline_tv", "state": "unavailable", "attributes": {"friendly_name": "Offline TV", "supported_features": 512}},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/states":
            return httpx.Response(200, json=states)
        if request.url.path == "/api/template":
            return httpx.Response(200, text="[]")
        return httpx.Response(404)

    backend = _make_backend(tmp_path, handler, ha_target_label="cast_target", ha_discover_all_media_players=True)
    targets = backend.list_targets()
    assert [t.id for t in targets] == ["media_player.living_room_tv"]


def test_ha_indieauth_oauth_exchange_persist_and_refresh(tmp_path):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path, request.content.decode()))
        if request.url.path == "/auth/token":
            body = request.content.decode()
            if "grant_type=authorization_code" in body:
                return httpx.Response(
                    200,
                    json={
                        "access_token": "oauth-access-1",
                        "refresh_token": "oauth-refresh-1",
                        "expires_in": 1800,
                        "token_type": "Bearer",
                    },
                )
            if "grant_type=refresh_token" in body:
                return httpx.Response(
                    200,
                    json={
                        "access_token": "oauth-access-2",
                        "expires_in": 1800,
                        "token_type": "Bearer",
                    },
                )
        if request.url.path == "/api/states":
            assert request.headers["Authorization"] == "Bearer oauth-access-2"
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    backend = _make_backend(tmp_path, handler, ha_token="")
    auth_url = backend.build_authorize_url(state="nonce123")
    assert "client_id=https%3A%2F%2Fcast.example.com%2F" in auth_url
    assert "redirect_uri=https%3A%2F%2Fcast.example.com%2Fauth%2Fcallback" in auth_url
    assert "state=nonce123" in auth_url

    backend.exchange_code("code-abc")
    auth_file = tmp_path / "ha_auth.json"
    assert auth_file.is_file()
    mode = stat.S_IMODE(os.stat(auth_file).st_mode)
    assert mode == 0o600
    assert backend.auth_mode() == "oauth"

    # Force expiry to trigger transparent refresh on next API call
    data = json.loads(auth_file.read_text())
    data["expires_at"] = int(time.time()) - 10
    auth_file.write_text(json.dumps(data))

    assert backend.list_targets() == []
    assert any("grant_type=refresh_token" in c[2] for c in calls)

    assert backend.logout() is True
    assert not auth_file.exists()


def test_ha_wake_before_play(tmp_path):
    events = []

    def handler(request: httpx.Request) -> httpx.Response:
        events.append((request.method, request.url.path))
        if request.url.path == "/api/services/media_player/turn_on":
            return httpx.Response(200, json=[])
        if request.url.path == "/api/states/media_player.bedroom_tv":
            return httpx.Response(200, json={"entity_id": "media_player.bedroom_tv", "state": "idle"})
        if request.url.path == "/api/services/media_player/play_media":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    backend = _make_backend(tmp_path, handler, ha_auto_wake=True, ha_wake_timeout=2.0)
    target = Target(id="media_player.bedroom_tv", name="Bedroom TV", state="off", backend="homeassistant")
    backend.play(target, "https://cast.example.com/media/abc/index.m3u8", "application/x-mpegURL", "Demo", "LIVE")

    paths = [p for _, p in events]
    assert "/api/services/media_player/turn_on" in paths
    assert "/api/services/media_player/play_media" in paths
    assert paths.index("/api/services/media_player/turn_on") < paths.index("/api/services/media_player/play_media")

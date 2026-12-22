"""Home Assistant target backend with IndieAuth OAuth2 and Long-Lived Token support."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from typing import Any
from urllib.parse import urlencode

import httpx

from ..config import Settings
from ..errors import CastError
from .base import Target, TargetBackend

log = logging.getLogger("cast.ha")

PLAY_MEDIA_FEATURE = 512
_LABEL_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class HAAuthStore:
    """Persists Home Assistant IndieAuth OAuth2 tokens to disk with 0600 permissions."""

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> dict[str, Any] | None:
        with self._lock:
            if not os.path.isfile(self.path):
                return None
            try:
                with open(self.path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict) and data.get("access_token"):
                    return data
            except (OSError, json.JSONDecodeError) as exc:
                log.warning("Failed to read HA auth store %s: %s", self.path, exc)
            return None

    def save(self, data: dict[str, Any]) -> None:
        with self._lock:
            parent = os.path.dirname(self.path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp = f"{self.path}.tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, indent=2)
                os.replace(tmp, self.path)
                os.chmod(self.path, 0o600)
            finally:
                if os.path.exists(tmp):
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass

    def clear(self) -> bool:
        with self._lock:
            if os.path.isfile(self.path):
                try:
                    os.remove(self.path)
                    return True
                except OSError:
                    return False
            return False


class HomeAssistantBackend(TargetBackend):
    """Dynamic media_player target discovery and playback via Home Assistant."""

    name = "homeassistant"

    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.settings = settings
        self.auth_store = HAAuthStore(os.path.join(settings.data_dir, "ha_auth.json"))
        self._client = client or httpx.Client(
            timeout=15.0,
            verify=settings.ha_verify_ssl,
            follow_redirects=True,
        )
        self._refresh_lock = threading.Lock()
        self._last_connected: bool | None = None

    @property
    def client_id(self) -> str:
        return f"{self.settings.public_url.rstrip('/')}/"

    @property
    def redirect_uri(self) -> str:
        return f"{self.settings.public_url.rstrip('/')}/auth/callback"

    def effective_ha_url(self) -> str:
        stored = self.auth_store.load()
        if stored and stored.get("ha_url"):
            return str(stored["ha_url"]).rstrip("/")
        return self.settings.ha_url.rstrip("/")

    def auth_mode(self) -> str:
        if self.auth_store.load():
            return "oauth"
        if self.settings.ha_token:
            return "token"
        return "unauthenticated"

    def is_configured(self) -> bool:
        return bool(self.effective_ha_url() and self.auth_mode() != "unauthenticated")

    def status(self) -> dict[str, Any]:
        return {
            "backend": self.name,
            "ha_url": self.effective_ha_url() or None,
            "auth_mode": self.auth_mode(),
            "ha_connected": bool(self.is_configured() and self._last_connected is not False),
            "target_label": self.settings.ha_target_label or None,
        }

    # ------------------------------------------------------------------ OAuth2 IndieAuth

    def build_authorize_url(self, state: str, ha_url: str | None = None) -> str:
        base = (ha_url or self.effective_ha_url()).strip().rstrip("/")
        if not base or not base.startswith(("http://", "https://")):
            raise CastError(
                400,
                "missing_ha_url",
                "Set HA_URL or enter your Home Assistant URL before signing in.",
            )
        params = urlencode(
            {
                "client_id": self.client_id,
                "redirect_uri": self.redirect_uri,
                "state": state,
                "response_type": "code",
            }
        )
        return f"{base}/auth/authorize?{params}"

    def exchange_code(self, code: str, ha_url: str | None = None) -> dict[str, Any]:
        base = (ha_url or self.effective_ha_url()).strip().rstrip("/")
        if not base:
            raise CastError(400, "missing_ha_url", "Home Assistant URL is not configured.")
        try:
            resp = self._client.post(
                f"{base}/auth/token",
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "client_id": self.client_id,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        except httpx.HTTPError as exc:
            raise CastError(502, "ha_oauth_failed", f"Could not reach Home Assistant token endpoint: {exc}")
        if resp.status_code != 200:
            raise CastError(502, "ha_oauth_failed", f"Home Assistant rejected authorization code (HTTP {resp.status_code}).")
        payload = resp.json()
        access_token = payload.get("access_token")
        if not access_token:
            raise CastError(502, "ha_oauth_failed", "Home Assistant token response did not include an access token.")
        expires_in = int(payload.get("expires_in") or 1800)
        record = {
            "ha_url": base,
            "access_token": access_token,
            "refresh_token": payload.get("refresh_token", ""),
            "token_type": payload.get("token_type", "Bearer"),
            "expires_at": int(time.time()) + expires_in,
        }
        self.auth_store.save(record)
        self._last_connected = True
        return record

    def refresh_access_token(self) -> str:
        with self._refresh_lock:
            stored = self.auth_store.load()
            if not stored or not stored.get("refresh_token"):
                raise CastError(401, "ha_auth_expired", "Home Assistant OAuth session expired. Sign in again.")
            base = str(stored.get("ha_url") or self.settings.ha_url).rstrip("/")
            try:
                resp = self._client.post(
                    f"{base}/auth/token",
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": stored["refresh_token"],
                        "client_id": self.client_id,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
            except httpx.HTTPError as exc:
                raise CastError(502, "ha_unreachable", f"Failed to refresh Home Assistant token: {exc}")
            if resp.status_code != 200:
                raise CastError(401, "ha_auth_expired", "Home Assistant refresh token was rejected. Sign in again.")
            payload = resp.json()
            access_token = payload.get("access_token")
            if not access_token:
                raise CastError(502, "ha_oauth_failed", "Home Assistant refresh response missing access_token.")
            expires_in = int(payload.get("expires_in") or 1800)
            stored["access_token"] = access_token
            stored["expires_at"] = int(time.time()) + expires_in
            if payload.get("refresh_token"):
                stored["refresh_token"] = payload["refresh_token"]
            self.auth_store.save(stored)
            return access_token

    def logout(self) -> bool:
        cleared = self.auth_store.clear()
        if not self.settings.ha_token:
            self._last_connected = False
        return cleared

    # ------------------------------------------------------------------ HTTP helpers

    def _get_token(self) -> tuple[str, bool]:
        """Return (bearer_token, is_oauth)."""
        stored = self.auth_store.load()
        if stored:
            expires_at = float(stored.get("expires_at") or 0)
            if expires_at and time.time() >= expires_at - 60 and stored.get("refresh_token"):
                return self.refresh_access_token(), True
            return str(stored["access_token"]), True
        if self.settings.ha_token:
            return self.settings.ha_token, False
        raise CastError(503, "ha_unauthenticated", "Home Assistant is not authenticated. Sign in or set HA_TOKEN.")

    def _request(self, method: str, path: str, json_body: dict[str, Any] | None = None) -> httpx.Response:
        base = self.effective_ha_url()
        if not base:
            raise CastError(503, "ha_not_configured", "Home Assistant URL is not configured.")
        token, is_oauth = self._get_token()
        url = f"{base}{path}"
        headers = {"Authorization": f"Bearer {token}"}
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        try:
            resp = self._client.request(method, url, headers=headers, json=json_body)
        except httpx.HTTPError as exc:
            self._last_connected = False
            raise CastError(502, "ha_unreachable", f"Could not reach Home Assistant: {type(exc).__name__}")

        if resp.status_code == 401 and is_oauth:
            token = self.refresh_access_token()
            headers["Authorization"] = f"Bearer {token}"
            try:
                resp = self._client.request(method, url, headers=headers, json=json_body)
            except httpx.HTTPError as exc:
                self._last_connected = False
                raise CastError(502, "ha_unreachable", f"Could not reach Home Assistant: {type(exc).__name__}")

        if resp.status_code == 401:
            self._last_connected = False
            raise CastError(401, "ha_unauthorized", "Home Assistant rejected the access token.")
        if resp.status_code >= 400:
            raise CastError(502, "ha_api_error", f"Home Assistant API returned HTTP {resp.status_code}.")
        self._last_connected = True
        return resp

    # ------------------------------------------------------------------ Target discovery & control

    def _labeled_entity_ids(self, label: str) -> set[str]:
        if not label or not _LABEL_RE.match(label):
            return set()
        try:
            resp = self._request(
                "POST",
                "/api/template",
                {"template": f"{{{{ label_entities('{label}') | list | tojson }}}}"},
            )
            parsed = json.loads(resp.text.strip())
            if isinstance(parsed, list):
                return {str(eid) for eid in parsed if isinstance(eid, str)}
        except (CastError, json.JSONDecodeError) as exc:
            log.warning("Failed to query HA label '%s': %s", label, exc)
        return set()

    def _device_models(self, entity_ids: list[str]) -> dict[str, str]:
        """Return {entity_id: hardware model} using one HA template call."""
        ids = [eid for eid in entity_ids if eid.startswith("media_player.") and "'" not in eid]
        if not ids:
            return {}
        template = (
            "{% set ns = namespace(out={}) %}{% for e in " + json.dumps(ids) + " %}"
            "{% set ns.out = dict(ns.out, **{e: device_attr(e, 'model') or ''}) %}{% endfor %}"
            "{{ ns.out | tojson }}"
        )
        try:
            resp = self._request("POST", "/api/template", {"template": template})
            parsed = json.loads(resp.text.strip())
            if isinstance(parsed, dict):
                return {str(k): str(v or "") for k, v in parsed.items()}
        except (CastError, json.JSONDecodeError) as exc:
            log.warning("Failed to query HA device models: %s", exc)
        return {}

    def target_state(self, entity_id: str) -> str:
        try:
            resp = self._request("GET", f"/api/states/{entity_id}")
            return str(resp.json().get("state") or "unknown")
        except CastError:
            return "unknown"

    def list_targets(self, refresh: bool = False) -> list[Target]:
        resp = self._request("GET", "/api/states")
        states = resp.json()
        if not isinstance(states, list):
            return []

        media_states = [
            s for s in states
            if isinstance(s, dict) and str(s.get("entity_id", "")).startswith("media_player.")
        ]

        label = self.settings.ha_target_label
        labeled_ids = self._labeled_entity_ids(label) if label else set()

        allow = set(self.settings.ha_allowlist)
        deny = set(self.settings.ha_denylist)

        selected: list[dict[str, Any]] = []
        if labeled_ids:
            selected = [s for s in media_states if s["entity_id"] in labeled_ids]
        elif self.settings.ha_discover_all_media_players:
            for s in media_states:
                if s.get("state") == "unavailable":
                    continue
                attrs = s.get("attributes") or {}
                features = int(attrs.get("supported_features") or 0)
                if features & PLAY_MEDIA_FEATURE:
                    selected.append(s)

        targets: list[Target] = []
        for s in selected:
            eid = str(s["entity_id"])
            if allow and eid not in allow:
                continue
            if eid in deny:
                continue
            attrs = s.get("attributes") or {}
            friendly = str(attrs.get("friendly_name") or eid.split(".", 1)[1].replace("_", " ").title())
            targets.append(
                Target(
                    id=eid,
                    name=friendly,
                    state=str(s.get("state") or "unknown"),
                    backend=self.name,
                    extra={
                        "entity_id": eid,
                        "app_name": attrs.get("app_name"),
                        "device_class": attrs.get("device_class"),
                    },
                )
            )
        models = self._device_models([t.id for t in targets])
        for t in targets:
            t.model = models.get(t.id, "")
        targets.sort(key=lambda t: (t.name.lower(), t.id.lower()))
        return targets

    def _wake_if_needed(self, target: Target) -> None:
        if not self.settings.ha_auto_wake:
            return
        if target.state not in ("off", "standby"):
            return
        log.info("Waking Home Assistant target %s (state=%s)", target.id, target.state)
        try:
            self._request("POST", "/api/services/media_player/turn_on", {"entity_id": target.id})
        except CastError as exc:
            log.warning("Wake call failed for %s: %s", target.id, exc.message)
            return

        deadline = time.time() + self.settings.ha_wake_timeout
        while time.time() < deadline:
            time.sleep(0.5)
            try:
                resp = self._request("GET", f"/api/states/{target.id}")
                state = str(resp.json().get("state") or "")
                if state and state not in ("off", "standby", "unavailable"):
                    return
            except CastError:
                return

    def play(
        self,
        target: Target,
        media_url: str,
        content_type: str,
        title: str,
        stream_type: str,
    ) -> None:
        self._wake_if_needed(target)
        payload: dict[str, Any] = {
            "entity_id": target.id,
            "media_content_id": media_url,
            "media_content_type": content_type,
            "extra": {
                "title": title or "Cast Stream",
                "stream_type": stream_type,
            },
        }
        self._request("POST", "/api/services/media_player/play_media", payload)

    def stop(self, target: Target) -> None:
        self._request("POST", "/api/services/media_player/media_stop", {"entity_id": target.id})

"""FastAPI application wiring API routes, OAuth2 IndieAuth, admin UI, and backends."""

from __future__ import annotations

import asyncio
import os
import threading
import base64
import hashlib
import hmac
import json
import logging
from pathlib import Path
from urllib.parse import urlencode
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastapi import FastAPI, Form, Header, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from . import __version__
from .bufferwatch import MAX_LIVE_BUFFER_SECONDS, BufferingDetector, next_buffer_seconds
from .backends import ChromecastBackend, HomeAssistantBackend, Target, TargetBackend, match_target
from .config import Settings, load_settings
from .errors import CastError
from .media import MediaManager, extract_url, format_resolution, pick_stream, ytdlp_info
from .versioncheck import latest_remote_version
from .logbuf import BUFFER, install as install_log_buffer
from .web import render_dashboard_page, render_login_page, render_logs_page, render_share_page

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cast")


def _clamp_buffer_seconds(value: Any) -> float | None:
    """Parse live_buffer_seconds: even seconds from 0 to 30. None if invalid."""
    try:
        secs = float(value)
    except (TypeError, ValueError):
        return None
    if secs != secs or secs < 0 or secs > 30:
        return None
    return float(int(round(secs / 2.0)) * 2)


RESOLUTION_CHOICES = ("auto", "2160p", "1080p", "720p", "480p")
RESOLUTION_HEIGHT = {"2160p": 2160, "1080p": 1080, "720p": 720, "480p": 480}
_TIER_ORDER = ["2160p", "1080p", "720p", "480p"]


class RuntimeSettings:
    """Persisted runtime settings shared by the WebUI, API, and iOS Shortcut casts."""

    def __init__(self, data_dir: str, default_seconds: float):
        self.path = os.path.join(data_dir, "settings.json")
        self.default_seconds = _clamp_buffer_seconds(default_seconds)
        if self.default_seconds is None:
            self.default_seconds = 8.0
        self._lock = threading.Lock()

    def live_buffer_seconds(self) -> float:
        with self._lock:
            try:
                with open(self.path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                val = _clamp_buffer_seconds(data.get("live_buffer_seconds"))
                if val is not None:
                    return val
            except (OSError, ValueError, AttributeError):
                pass
        return self.default_seconds

    def set_live_buffer_seconds(self, seconds: float) -> float:
        with self._lock:
            data: dict[str, Any] = {}
            try:
                with open(self.path, "r", encoding="utf-8") as fh:
                    loaded = json.load(fh)
                if isinstance(loaded, dict):
                    data = loaded
            except (OSError, ValueError):
                pass
            data["live_buffer_seconds"] = int(seconds) if float(seconds).is_integer() else seconds
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        return float(seconds)


    def _map(self, key: str) -> dict[str, str]:
        with self._lock:
            data = _read_settings_file(self.path)
        raw = data.get(key)
        if not isinstance(raw, dict):
            return {}
        return {str(k): str(v) for k, v in raw.items() if isinstance(v, str)}

    def target_max_resolution(self) -> dict[str, str]:
        return {k: v for k, v in self._map("target_max_resolution").items() if v in RESOLUTION_CHOICES}

    def learned_max_resolution(self) -> dict[str, str]:
        return {k: v for k, v in self._map("learned_max_resolution").items() if v in RESOLUTION_HEIGHT}

    def set_target_max_resolution(self, updates: dict[str, str]) -> None:
        with self._lock:
            data = _read_settings_file(self.path)
            chosen = data.get("target_max_resolution") if isinstance(data.get("target_max_resolution"), dict) else {}
            learned = data.get("learned_max_resolution") if isinstance(data.get("learned_max_resolution"), dict) else {}
            for tid, value in updates.items():
                if value == "auto":
                    chosen.pop(tid, None)
                    learned.pop(tid, None)  # reset to auto: learn fresh
                else:
                    chosen[tid] = value
            data["target_max_resolution"] = chosen
            data["learned_max_resolution"] = learned
            _write_settings_file(self.path, data)

    def set_learned_max_resolution(self, target_id: str, tier: str) -> None:
        with self._lock:
            data = _read_settings_file(self.path)
            learned = data.get("learned_max_resolution") if isinstance(data.get("learned_max_resolution"), dict) else {}
            learned[target_id] = tier
            data["learned_max_resolution"] = learned
            _write_settings_file(self.path, data)

    def target_live_buffer_seconds(self) -> dict[str, int]:
        """Per-target live buffer raised automatically after repeated buffering."""
        with self._lock:
            data = _read_settings_file(self.path)
        raw = data.get("target_live_buffer_seconds")
        if not isinstance(raw, dict):
            return {}
        out: dict[str, int] = {}
        for k, v in raw.items():
            val = _clamp_buffer_seconds(v)
            if val:
                out[str(k)] = int(val)
        return out

    def set_target_live_buffer_seconds(self, target_id: str, seconds: int) -> None:
        with self._lock:
            data = _read_settings_file(self.path)
            saved = data.get("target_live_buffer_seconds") if isinstance(data.get("target_live_buffer_seconds"), dict) else {}
            saved[target_id] = int(seconds)
            data["target_live_buffer_seconds"] = saved
            _write_settings_file(self.path, data)

    def effective_live_buffer_seconds(self, target_id: str, base: float) -> float:
        """The larger of the requested/global buffer and the target's automatic buffer."""
        auto = self.target_live_buffer_seconds().get(target_id)
        return float(max(base, auto)) if auto else float(base)

def _read_settings_file(path: str) -> dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_settings_file(path: str, data: dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)




def _height_tier(height: int) -> str:
    if height >= 2160:
        return "2160p"
    if height >= 1080:
        return "1080p"
    if height >= 720:
        return "720p"
    return "480p"


def _model_initial_cap(model: str) -> str | None:
    m = (model or "").lower()
    if not m:
        return None
    if any(k in m for k in ("nest hub", "home hub", "smart display")):
        return "1080p"
    if "chromecast" in m and not any(k in m for k in ("ultra", "google tv", "4k")):
        return "1080p"
    return None


def _lower_tier(tier: str) -> str | None:
    order = ["2160p", "1080p", "720p"]
    if tier not in order:
        return None
    i = order.index(tier)
    if i + 1 >= len(order):
        return None
    return order[i + 1]


_PLAY_GEN: dict[str, int] = {}
_PLAY_GEN_LOCK = threading.Lock()


def _bump_play_gen(target_id: str) -> int:
    with _PLAY_GEN_LOCK:
        _PLAY_GEN[target_id] = _PLAY_GEN.get(target_id, 0) + 1
        return _PLAY_GEN[target_id]


def _play_gen(target_id: str) -> int:
    with _PLAY_GEN_LOCK:
        return _PLAY_GEN.get(target_id, 0)


SESSION_COOKIE = "cast_session"
OAUTH_STATE_COOKIE = "cast_oauth_state"


STATIC_DIR = Path(__file__).resolve().parent / "static"
ICON_FILES = {"icon-192.png", "icon-512.png", "icon-maskable-192.png", "icon-maskable-512.png"}

MANIFEST = {
    "name": "Cast to TV",
    "short_name": "Cast to TV",
    "id": "/",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "background_color": "#0e0f11",
    "theme_color": "#0e0f11",
    "icons": [
        {"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "/icons/icon-maskable-192.png", "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
        {"src": "/icons/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
    "share_target": {
        "action": "/share",
        "method": "GET",
        "params": {"title": "title", "text": "text", "url": "url"},
    },
}


def _safe_next(value: str | None) -> str:
    """Only allow returning to the share page after sign-in."""
    value = (value or "").strip()
    if value in ("/share", "/logs") or value.startswith("/share?"):
        if "\\" not in value and "\r" not in value and "\n" not in value:
            return value
    return ""


def _shared_link(*values: str) -> tuple[str, str]:
    """Find the first http(s) link in the shared url, text, or title."""
    problem = ""
    for value in values:
        if not (value or "").strip():
            continue
        try:
            return extract_url(value), ""
        except CastError as exc:
            if exc.code != "no_url_found" and not problem:
                problem = exc.message
    return "", problem or "No link found in what was shared."


def _err(status: int, code: str, message: str, **extra: Any) -> JSONResponse:
    return JSONResponse({"ok": False, "error": code, "message": message, **extra}, status_code=status)


def _sign_value(secret_key: str, payload: dict[str, Any]) -> str:
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()
    sig = hmac.new(secret_key.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def _verify_value(secret_key: str, token: str | None) -> dict[str, Any] | None:
    if not secret_key or not token or "." not in token:
        return None
    raw, sig = token.rsplit(".", 1)
    expected = hmac.new(secret_key.encode(), raw.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(raw.encode()).decode())
        if isinstance(data, dict) and float(data.get("exp", 0)) > time.time():
            return data
    except Exception:
        return None
    return None


def create_app(
    settings: Settings | None = None,
    ha_backend: HomeAssistantBackend | None = None,
    chromecast_backend: ChromecastBackend | None = None,
    media_manager: MediaManager | None = None,
) -> FastAPI:
    cfg = settings or load_settings()
    ha = ha_backend or HomeAssistantBackend(cfg)
    cc = chromecast_backend or ChromecastBackend(cfg)
    media = media_manager or MediaManager(cfg)
    runtime = RuntimeSettings(cfg.data_dir, cfg.live_buffer_seconds)
    pool = ThreadPoolExecutor(max_workers=4)

    app = FastAPI(title="Cast", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = cfg
    app.state.ha_backend = ha
    app.state.chromecast_backend = cc
    app.state.media = media

    def active_backend() -> TargetBackend:
        if cfg.backend == "homeassistant":
            return ha
        if cfg.backend == "chromecast":
            return cc
        return ha if ha.is_configured() else cc

    def is_secure_cookie() -> bool:
        return cfg.public_url.startswith("https://")

    def has_valid_bearer(authorization: str | None, x_cast_token: str | None) -> bool:
        if not cfg.cast_token:
            return False
        supplied = ""
        if authorization and authorization.lower().startswith("bearer "):
            supplied = authorization[7:].strip()
        elif x_cast_token:
            supplied = x_cast_token.strip()
        return bool(supplied) and hmac.compare_digest(supplied.encode(), cfg.cast_token.encode())

    def has_valid_session(request: Request) -> bool:
        if not cfg.cast_token:
            return False
        cookie = request.cookies.get(SESSION_COOKIE)
        data = _verify_value(cfg.cast_token, cookie)
        return bool(data and data.get("admin") is True)

    def authorized(request: Request, authorization: str | None, x_cast_token: str | None) -> bool:
        return has_valid_bearer(authorization, x_cast_token) or has_valid_session(request)

    async def read_json(request: Request) -> dict[str, Any]:
        body = await request.body()
        if not body:
            return {}
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            raise CastError(400, "invalid_json", "Request body must be valid JSON.")
        if not isinstance(data, dict):
            raise CastError(400, "invalid_json", "Request body must be a JSON object.")
        return data

    @app.exception_handler(CastError)
    async def cast_error_handler(_: Request, exc: CastError) -> JSONResponse:
        return _err(exc.status, exc.code, exc.message)

    request_log = logging.getLogger("cast.requests")

    @app.middleware("http")
    async def log_requests(request: Request, call_next: Any) -> Any:
        started = time.monotonic()
        path = request.url.path
        query = request.url.query
        try:
            response = await call_next(request)
        except Exception:
            request_log.exception("%s %s failed", request.method, path)
            raise
        if path not in ("/api/logs", "/healthz") and not path.startswith("/icons/"):
            client_host = request.client.host if request.client else "-"
            target = path + ("?" + query if query else "")
            status = response.status_code
            level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
            request_log.log(
                level,
                "%s %s %s %d %.0fms",
                client_host,
                request.method,
                target,
                status,
                (time.monotonic() - started) * 1000,
            )
        return response

    # ---------------------------------------------------------------- Health & Status

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        backend = active_backend()
        targets_count = 0
        try:
            targets_count = len(backend.list_targets())
        except Exception:
            targets_count = 0
        ha_connected = bool(backend is ha and ha.status().get("ha_connected"))
        return {
            "ok": True,
            "version": __version__,
            "backend": backend.name,
            "ha_connected": ha_connected,
            "targets_count": targets_count,
        }

    @app.get("/api/status")
    def api_status(
        request: Request,
        authorization: str | None = Header(None),
        x_cast_token: str | None = Header(None),
    ) -> Any:
        if not authorized(request, authorization, x_cast_token):
            return _err(401, "unauthorized", "Missing or invalid token.")
        backend = active_backend()
        return {
            "ok": True,
            "version": __version__,
            "configured_backend": cfg.backend,
            "active_backend": backend.name,
            "homeassistant": ha.status(),
            "chromecast": cc.status(),
            "active_streams": media.active_jobs_summary(),
        }

    # ---------------------------------------------------------------- Targets

    def _list_targets_payload(refresh: bool = False) -> dict[str, Any]:
        backend = active_backend()
        targets = backend.list_targets(refresh=refresh)
        return {
            "ok": True,
            "backend": backend.name,
            "targets": [t.to_public_dict() for t in targets],
            "names": [t.name for t in targets],
        }

    @app.get("/tvs")
    @app.get("/targets")
    async def list_targets(
        request: Request,
        refresh: bool = Query(False),
        authorization: str | None = Header(None),
        x_cast_token: str | None = Header(None),
    ) -> Any:
        if not authorized(request, authorization, x_cast_token):
            return _err(401, "unauthorized", "Missing or invalid token.")
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(pool, _list_targets_payload, refresh)


    def _target_state_now(backend: TargetBackend, target_id: str) -> str:
        getter = getattr(backend, "target_state", None)
        if callable(getter):
            try:
                return str(getter(target_id) or "unknown")
            except Exception:
                return "unknown"
        try:
            for t in backend.list_targets():
                if t.id == target_id:
                    return t.state
        except Exception:
            return "unknown"
        return "unknown"

    def _fallback_monitor(
        *,
        target_id: str,
        target_name: str,
        mid: str,
        gen: int,
        height: int,
        info: dict[str, Any],
        audio_lang: str,
        live_buffer_seconds: float,
        backend: TargetBackend,
    ) -> None:
        tier = _height_tier(height)
        deadline = time.time() + 9.0
        saw_playing = False
        failed = False
        while time.time() < deadline:
            if _play_gen(target_id) != gen:
                return
            state = _target_state_now(backend, target_id)
            if state in ("playing", "buffering", "paused"):
                saw_playing = True
            elif state in ("idle", "off", "unknown", "standby") and not saw_playing:
                fetches = media.segment_fetches(mid) if mid else 0
                if fetches == 0 or state != "unknown":
                    # Give the receiver a moment; only fail if it stays away from playback.
                    if time.time() > deadline - 1.5:
                        failed = True
                        break
            time.sleep(0.7)
        if _play_gen(target_id) != gen:
            return
        if not failed:
            state = _target_state_now(backend, target_id)
            fetches = media.segment_fetches(mid) if mid else 1
            if not saw_playing and state in ("idle", "off", "unknown", "standby"):
                failed = True
            elif mid and fetches == 0 and state in ("idle", "off", "unknown", "standby"):
                failed = True
        if not failed:
            return
        nxt = _lower_tier(tier)
        if not nxt:
            return
        log.info("auto resolution fallback target=%s from=%s to=%s", target_id, tier, nxt)
        try:
            pick = pick_stream(info, quality=nxt, audio_lang=audio_lang)
        except Exception as exc:
            log.warning("fallback pick failed: %s", exc)
            return
        if int(pick.get("height") or 0) >= height:
            nxt2 = _lower_tier(nxt)
            if not nxt2:
                return
            nxt = nxt2
            pick = pick_stream(info, quality=nxt, audio_lang=audio_lang)
        target = Target(id=target_id, name=target_name, state="idle", backend=backend.name)
        try:
            with media.target_lock(target_id):
                if _play_gen(target_id) != gen:
                    return
                media.stop_target_job(target_id, retire=True)
                stream_url = pick.get("url")
                job = None
                if pick.get("live_buffer"):
                    stream_url, binfo = media.start_live_buffer(
                        target_id, target_name, pick, live_buffer_seconds=live_buffer_seconds
                    )
                    job = binfo.pop("job")
                elif pick.get("remux"):
                    stream_url, job = media.start_remux(target_id, target_name, pick)
                backend.play(
                    target=target,
                    media_url=stream_url,
                    content_type=pick["content_type"],
                    title=pick.get("title") or "",
                    stream_type=pick["stream_type"],
                )
                if job:
                    media.register_job(target_id, job)
        except Exception as exc:
            log.warning("fallback replay failed: %s", exc)
            return
        time.sleep(6)
        if _play_gen(target_id) != gen:
            return
        state = _target_state_now(backend, target_id)
        if state in ("playing", "buffering", "paused"):
            runtime.set_learned_max_resolution(target_id, _height_tier(int(pick.get("height") or 0)) if int(pick.get("height") or 0) else nxt)
            log.info("learned max resolution target=%s tier=%s", target_id, nxt)

    def _buffering_monitor(
        *,
        target_id: str,
        gen: int,
        backend: TargetBackend,
    ) -> None:
        """Watch a live playback target and raise its saved live buffer after repeated buffering.

        Reads the target state only (no playback commands). The new value applies
        to later casts on that target; the running stream is not restarted.
        """
        getter = getattr(backend, "target_state", None)
        if not callable(getter):
            return
        detector = BufferingDetector()
        gone = 0
        while True:
            # Faster than the ~0.5s playing windows seen on the affected display,
            # so short playing states between buffering periods are not missed.
            time.sleep(0.2)
            if _play_gen(target_id) != gen:
                return
            job = next((j for j in media.active_jobs_summary() if j.get("target_id") == target_id), None)
            if not job or not job.get("running") or job.get("mode") != "live_buffer":
                return
            state = _target_state_now(backend, target_id)
            if state in ("idle", "off", "standby", "unavailable"):
                gone += 1
                if gone >= 8 and detector.seen_playing:
                    return
            else:
                gone = 0
            if not detector.observe(state, time.monotonic()):
                continue
            base = runtime.live_buffer_seconds()
            current = runtime.effective_live_buffer_seconds(target_id, base)
            if current >= MAX_LIVE_BUFFER_SECONDS:
                log.info("repeated buffering target=%s live buffer already at %ds", target_id, MAX_LIVE_BUFFER_SECONDS)
                return
            new = next_buffer_seconds(current)
            runtime.set_target_live_buffer_seconds(target_id, new)
            log.info(
                "repeated buffering target=%s auto live buffer %ds -> %ds (applies to the next cast)",
                target_id,
                int(current),
                new,
            )

    # ---------------------------------------------------------------- Play & Stop

    @app.post("/play")
    async def play(
        request: Request,
        authorization: str | None = Header(None),
        x_cast_token: str | None = Header(None),
    ) -> Any:
        if not authorized(request, authorization, x_cast_token):
            return _err(401, "unauthorized", "Missing or invalid token.")
        data = await read_json(request)
        url = extract_url(data.get("url"))
        target_query = data.get("target") or data.get("tv")
        dry_run = bool(data.get("dry_run", False))
        quality = str(data.get("quality") or "best")
        audio_lang = str(data.get("audio_lang") or cfg.audio_lang or "original")
        if data.get("live_buffer_seconds") is not None:
            live_buffer_seconds = _clamp_buffer_seconds(data.get("live_buffer_seconds"))
            if live_buffer_seconds is None:
                return _err(400, "invalid_live_buffer_seconds", "live_buffer_seconds must be between 0 and 30.")
        else:
            live_buffer_seconds = runtime.live_buffer_seconds()

        loop = asyncio.get_running_loop()
        backend = active_backend()

        auto_mode = False
        cached_info: dict[str, Any] = {}

        def _resolve() -> tuple[Target, dict[str, Any], bool]:
            targets = backend.list_targets()
            target = match_target(targets, target_query, cfg.default_target)
            if target.state == "unavailable":
                raise CastError(503, "target_unavailable", f"Target '{target.name}' is unavailable in Home Assistant.")
            info = ytdlp_info(url, timeout=cfg.ytdlp_timeout)
            cached_info["info"] = info
            effective = quality
            is_auto = False
            setting = runtime.target_max_resolution().get(target.id, "auto")
            if quality in ("best", "auto", "") and setting != "auto":
                effective = setting
            elif quality in ("best", "auto", ""):
                is_auto = True
                learned = runtime.learned_max_resolution().get(target.id)
                if learned:
                    effective = learned
                else:
                    guess = _model_initial_cap(target.model)
                    effective = guess or "best"
            pick = pick_stream(info, quality=effective, audio_lang=audio_lang)
            return target, pick, is_auto

        target, pick, auto_mode = await loop.run_in_executor(pool, _resolve)
        live_buffer_seconds = runtime.effective_live_buffer_seconds(target.id, live_buffer_seconds)

        base: dict[str, Any] = {
            "target": target.id,
            "target_name": target.name,
            "backend": backend.name,
            "title": pick.get("title") or "",
            "resolution": format_resolution(pick),
            "live": bool(pick.get("live")),
            "content_type": pick["content_type"],
            "format_id": pick.get("format_id"),
            "audio_lang": audio_lang,
            "live_buffer_seconds": live_buffer_seconds,
            "dry_run": dry_run,
        }
        if pick.get("audio_language"):
            base["audio_language"] = pick.get("audio_language")
        if dry_run:
            return {"ok": True, **base}

        def _start() -> dict[str, Any]:
            with media.target_lock(target.id):
                media.stop_target_job(target.id, retire=True)
                stream_url = pick["url"]
                extra: dict[str, Any] = {"delivery": "direct"}
                job: dict[str, Any] | None = None
                if pick.get("live_buffer"):
                    stream_url, binfo = media.start_live_buffer(
                        target.id, target.name, pick, live_buffer_seconds=live_buffer_seconds
                    )
                    job = binfo.pop("job")
                    extra = {"delivery": "local_live_buffer", "buffer": binfo}
                elif pick.get("remux"):
                    stream_url, job = media.start_remux(target.id, target.name, pick)
                    extra = {"delivery": "remux"}
                try:
                    backend.play(
                        target=target,
                        media_url=stream_url,
                        content_type=pick["content_type"],
                        title=pick.get("title") or "",
                        stream_type=pick["stream_type"],
                    )
                except CastError:
                    media._stop_job(job)
                    raise
                if job:
                    media.register_job(target.id, job)
                return extra

        extra = await loop.run_in_executor(pool, _start)
        base.update(extra)
        log.info(
            "play target=%s backend=%s title=%r res=%s delivery=%s",
            target.id,
            backend.name,
            pick.get("title"),
            base["resolution"],
            base.get("delivery"),
        )
        if (
            auto_mode
            and int(pick.get("height") or 0) > 720
            and base.get("delivery") in ("local_live_buffer", "remux")
        ):
            mid = ""
            for j in media.active_jobs_summary():
                if j.get("target_id") == target.id:
                    mid = str(j.get("mid") or "")
            gen = _bump_play_gen(target.id)
            threading.Thread(
                target=_fallback_monitor,
                kwargs={
                    "target_id": target.id,
                    "target_name": target.name,
                    "mid": mid,
                    "gen": gen,
                    "height": int(pick.get("height") or 0),
                    "info": cached_info.get("info") or {},
                    "audio_lang": audio_lang,
                    "live_buffer_seconds": live_buffer_seconds,
                    "backend": backend,
                },
                daemon=True,
            ).start()
        else:
            gen = _bump_play_gen(target.id)
        if base.get("delivery") == "local_live_buffer" and callable(getattr(backend, "target_state", None)):
            threading.Thread(
                target=_buffering_monitor,
                kwargs={"target_id": target.id, "gen": gen, "backend": backend},
                daemon=True,
            ).start()
        return {"ok": True, **base}

    @app.post("/stop")
    async def stop(
        request: Request,
        authorization: str | None = Header(None),
        x_cast_token: str | None = Header(None),
    ) -> Any:
        if not authorized(request, authorization, x_cast_token):
            return _err(401, "unauthorized", "Missing or invalid token.")
        data = await read_json(request)
        target_query = data.get("target") or data.get("tv")
        backend = active_backend()
        loop = asyncio.get_running_loop()

        def _stop_all() -> Target:
            targets = backend.list_targets()
            target = match_target(targets, target_query, cfg.default_target)
            _bump_play_gen(target.id)
            with media.target_lock(target.id):
                had_job = media.stop_target_job(target.id)
                try:
                    backend.stop(target)
                except CastError:
                    if not had_job:
                        raise
            return target

        target = await loop.run_in_executor(pool, _stop_all)
        return {"ok": True, "target": target.id, "target_name": target.name, "stopped": True}

    # ---------------------------------------------------------------- Runtime Settings

    def _settings_payload() -> dict[str, Any]:
        secs = runtime.live_buffer_seconds()
        plan = media.live_buffer_plan(secs)
        return {
            "ok": True,
            "live_buffer_seconds": int(secs),
            "reserve_segments": plan["reserve"],
            "prefill_segments": plan["prefill"],
            "target_max_resolution": runtime.target_max_resolution(),
            "learned_max_resolution": runtime.learned_max_resolution(),
            "target_live_buffer_seconds": runtime.target_live_buffer_seconds(),
        }

    @app.get("/settings")
    def get_settings(
        request: Request,
        authorization: str | None = Header(None),
        x_cast_token: str | None = Header(None),
    ) -> Any:
        if not authorized(request, authorization, x_cast_token):
            return _err(401, "unauthorized", "Missing or invalid token.")
        return _settings_payload()

    async def _update_settings(
        request: Request,
        authorization: str | None,
        x_cast_token: str | None,
    ) -> Any:
        if not authorized(request, authorization, x_cast_token):
            return _err(401, "unauthorized", "Missing or invalid token.")
        data = await read_json(request)
        if "target_max_resolution" in data:
            updates = data.get("target_max_resolution")
            if not isinstance(updates, dict):
                return _err(400, "invalid_target_max_resolution", "target_max_resolution must be an object of target id to resolution.")
            clean: dict[str, str] = {}
            for tid, value in updates.items():
                val = str(value or "").strip().lower()
                if val not in RESOLUTION_CHOICES:
                    return _err(400, "invalid_target_max_resolution", "Resolution must be auto, 2160p, 1080p, 720p, or 480p.")
                clean[str(tid)] = val
            runtime.set_target_max_resolution(clean)
        if "live_buffer_seconds" in data:
            secs = _clamp_buffer_seconds(data.get("live_buffer_seconds"))
            if secs is None:
                return _err(400, "invalid_live_buffer_seconds", "live_buffer_seconds must be between 0 and 30.")
            runtime.set_live_buffer_seconds(secs)
        elif "target_max_resolution" not in data:
            return _err(400, "invalid_settings", "Provide live_buffer_seconds or target_max_resolution.")
        return _settings_payload()

    @app.post("/settings")
    async def post_settings(
        request: Request,
        authorization: str | None = Header(None),
        x_cast_token: str | None = Header(None),
    ) -> Any:
        return await _update_settings(request, authorization, x_cast_token)

    @app.patch("/settings")
    async def patch_settings(
        request: Request,
        authorization: str | None = Header(None),
        x_cast_token: str | None = Header(None),
    ) -> Any:
        return await _update_settings(request, authorization, x_cast_token)

    # ---------------------------------------------------------------- Media Serving

    @app.get("/media/{mid}/{name}")
    def serve_media(mid: str, name: str) -> Any:
        media.cleanup_media()
        if name != "index.m3u8":
            media.note_segment_fetch(mid, name)
        if name == "index.m3u8":
            paced = media.paced_playlist(mid)
            if paced is not None:
                return Response(
                    paced,
                    media_type="application/vnd.apple.mpegurl",
                    headers={
                        "Cache-Control": "no-cache, no-store, must-revalidate",
                        "Access-Control-Allow-Origin": "*",
                    },
                )
        resolved = media.resolve_media_file(mid, name)
        if not resolved:
            return _err(404, "not_found", "Not found.")
        path, ctype, cache = resolved
        return FileResponse(
            path,
            media_type=ctype,
            headers={"Cache-Control": cache, "Access-Control-Allow-Origin": "*"},
        )

    # ---------------------------------------------------------------- Admin UI & HA IndieAuth OAuth2

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, notice: str = Query("")) -> HTMLResponse:
        if not has_valid_session(request):
            return HTMLResponse(render_login_page(version=__version__))
        backend = active_backend()
        targets_list: list[dict[str, Any]] = []
        targets_error = ""
        try:
            targets_list = [t.to_public_dict() for t in backend.list_targets()]
        except CastError as exc:
            targets_error = exc.message
        except Exception as exc:
            targets_error = str(exc)
        return HTMLResponse(
            render_dashboard_page(
                version=__version__,
                active_backend=backend.name,
                configured_backend=cfg.backend,
                ha_status=ha.status(),
                chromecast_status=cc.status(),
                targets=targets_list,
                targets_error=targets_error,
                active_jobs=media.active_jobs_summary(),
                live_buffer_seconds=int(runtime.live_buffer_seconds()),
                notice=notice,
                target_max_resolution=runtime.target_max_resolution(),
                learned_max_resolution=runtime.learned_max_resolution(),
                target_live_buffer_seconds=runtime.target_live_buffer_seconds(),
                latest_version=latest_remote_version(),
            )
        )

    # ---------------------------------------------------------------- Live logs

    install_log_buffer()

    @app.get("/logs", response_class=HTMLResponse)
    def logs_page(request: Request) -> HTMLResponse:
        if not has_valid_session(request):
            return HTMLResponse(render_login_page(version=__version__, next_path="/logs"))
        return HTMLResponse(render_logs_page(version=__version__, latest_version=latest_remote_version()))

    @app.get("/api/logs")
    async def api_logs(
        request: Request,
        after: int = Query(0, ge=0),
        wait: float = Query(0, ge=0, le=25),
        authorization: str | None = Header(None),
        x_cast_token: str | None = Header(None),
    ) -> Any:
        if not authorized(request, authorization, x_cast_token):
            return _err(401, "unauthorized", "Missing or invalid token.")
        data = await run_in_threadpool(BUFFER.since, after, wait)
        data["ok"] = True
        data["loggers"] = BUFFER.loggers()
        return JSONResponse(data, headers={"Cache-Control": "no-store"})

    # ---------------------------------------------------------------- Android web app (Cast to TV)

    @app.get("/manifest.webmanifest")
    def manifest() -> Response:
        return Response(
            json.dumps(MANIFEST),
            media_type="application/manifest+json",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/icons/{name}")
    def icon(name: str) -> Any:
        if name not in ICON_FILES:
            return _err(404, "not_found", "Not found.")
        return FileResponse(STATIC_DIR / name, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/share", response_class=HTMLResponse)
    def share(
        request: Request,
        title: str = Query(""),
        text: str = Query(""),
        url: str = Query(""),
    ) -> Any:
        if not has_valid_session(request):
            query = urlencode([(k, v) for k, v in (("title", title), ("text", text), ("url", url)) if v])
            next_path = "/share" + ("?" + query if query else "")
            return HTMLResponse(render_login_page(version=__version__, next_path=next_path))
        link, problem = _shared_link(url, text, title)
        return HTMLResponse(render_share_page(version=__version__, url=link, error="" if link else problem))

    @app.post("/admin/login")
    def admin_login(token: str = Form(...), next: str = Form("")) -> Any:
        next_path = _safe_next(next)
        if not cfg.cast_token or not hmac.compare_digest(token.strip().encode(), cfg.cast_token.encode()):
            return HTMLResponse(
                render_login_page(error="Invalid API token.", version=__version__, next_path=next_path),
                status_code=401,
            )
        signed = _sign_value(cfg.cast_token, {"admin": True, "exp": time.time() + 86400 * 7})
        resp = RedirectResponse(url=next_path or "/", status_code=303)
        resp.set_cookie(
            SESSION_COOKIE,
            signed,
            max_age=86400 * 7,
            httponly=True,
            samesite="lax",
            secure=is_secure_cookie(),
        )
        return resp

    @app.post("/admin/logout")
    def admin_logout() -> RedirectResponse:
        resp = RedirectResponse(url="/", status_code=303)
        resp.delete_cookie(SESSION_COOKIE)
        return resp

    @app.get("/auth/login")
    def auth_login(
        request: Request,
        ha_url: str = Query(""),
        authorization: str | None = Header(None),
        x_cast_token: str | None = Header(None),
    ) -> Any:
        if not authorized(request, authorization, x_cast_token):
            return RedirectResponse(url="/", status_code=303)
        target_ha_url = (ha_url or ha.effective_ha_url()).strip().rstrip("/")
        state = secrets.token_urlsafe(24)
        authorize_url = ha.build_authorize_url(state=state, ha_url=target_ha_url)
        signed_state = _sign_value(
            cfg.cast_token,
            {"state": state, "ha_url": target_ha_url, "exp": time.time() + 600},
        )
        resp = RedirectResponse(url=authorize_url, status_code=302)
        resp.set_cookie(
            OAUTH_STATE_COOKIE,
            signed_state,
            max_age=600,
            httponly=True,
            samesite="lax",
            secure=is_secure_cookie(),
        )
        return resp

    @app.get("/auth/callback")
    def auth_callback(
        request: Request,
        code: str = Query(""),
        state: str = Query(""),
    ) -> RedirectResponse:
        cookie_data = _verify_value(cfg.cast_token, request.cookies.get(OAUTH_STATE_COOKIE))
        if not code or not state or not cookie_data or not hmac.compare_digest(str(cookie_data.get("state", "")), state):
            resp = RedirectResponse(url="/?notice=ha_oauth_error", status_code=303)
            resp.delete_cookie(OAUTH_STATE_COOKIE)
            return resp
        try:
            ha.exchange_code(code=code, ha_url=str(cookie_data.get("ha_url") or ""))
        except CastError:
            resp = RedirectResponse(url="/?notice=ha_oauth_error", status_code=303)
            resp.delete_cookie(OAUTH_STATE_COOKIE)
            return resp
        resp = RedirectResponse(url="/?notice=ha_connected", status_code=303)
        resp.delete_cookie(OAUTH_STATE_COOKIE)
        return resp

    @app.post("/auth/logout")
    def auth_logout(
        request: Request,
        authorization: str | None = Header(None),
        x_cast_token: str | None = Header(None),
    ) -> Any:
        if not authorized(request, authorization, x_cast_token):
            return _err(401, "unauthorized", "Missing or invalid token.")
        ha.logout()
        if "text/html" in (request.headers.get("accept") or ""):
            return RedirectResponse(url="/?notice=ha_disconnected", status_code=303)
        return {"ok": True, "logged_out": True}

    return app


app = create_app()

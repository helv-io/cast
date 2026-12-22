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
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastapi import FastAPI, Form, Header, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

from . import __version__
from .backends import ChromecastBackend, HomeAssistantBackend, Target, TargetBackend, match_target
from .config import Settings, load_settings
from .errors import CastError
from .media import MediaManager, extract_url, format_resolution, pick_stream, ytdlp_info
from .web import render_dashboard_page, render_login_page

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


SESSION_COOKIE = "cast_session"
OAUTH_STATE_COOKIE = "cast_oauth_state"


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

        def _resolve() -> tuple[Target, dict[str, Any]]:
            targets = backend.list_targets()
            target = match_target(targets, target_query, cfg.default_target)
            info = ytdlp_info(url, timeout=cfg.ytdlp_timeout)
            pick = pick_stream(info, quality=quality, audio_lang=audio_lang)
            return target, pick

        target, pick = await loop.run_in_executor(pool, _resolve)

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
                media.stop_target_job(target.id)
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
        if "live_buffer_seconds" not in data:
            return _err(400, "invalid_settings", "Provide live_buffer_seconds.")
        secs = _clamp_buffer_seconds(data.get("live_buffer_seconds"))
        if secs is None:
            return _err(400, "invalid_live_buffer_seconds", "live_buffer_seconds must be between 0 and 30.")
        runtime.set_live_buffer_seconds(secs)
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
            )
        )

    @app.post("/admin/login")
    def admin_login(token: str = Form(...)) -> Any:
        if not cfg.cast_token or not hmac.compare_digest(token.strip().encode(), cfg.cast_token.encode()):
            return HTMLResponse(
                render_login_page(error="Invalid API token.", version=__version__),
                status_code=401,
            )
        signed = _sign_value(cfg.cast_token, {"admin": True, "exp": time.time() + 86400 * 7})
        resp = RedirectResponse(url="/", status_code=303)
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

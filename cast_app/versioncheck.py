"""Cached, non-blocking check for a newer published cast version."""

from __future__ import annotations

import json
import threading
import time
import urllib.request

_CACHE_SECONDS = 6 * 3600
_TIMEOUT = 3
_lock = threading.Lock()
_state = {"version": "", "checked_at": 0.0, "running": False}

_URLS = (
    "https://api.github.com/repos/helv-io/cast/releases/latest",
    "https://raw.githubusercontent.com/helv-io/cast/main/VERSION",
    "https://api.github.com/repos/helv-io/cast/tags",
)


def _fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "cast-version-check", "Accept": "application/json, text/plain"})
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
        body = resp.read(200_000).decode("utf-8", "replace").strip()
    if url.endswith("/releases/latest"):
        data = json.loads(body)
        return str(data.get("tag_name") or "").lstrip("vV")
    if url.endswith("/tags"):
        data = json.loads(body)
        if isinstance(data, list) and data:
            return str(data[0].get("name") or "").lstrip("vV")
        return ""
    return body.splitlines()[0].strip().lstrip("vV") if body else ""


def _refresh() -> None:
    found = ""
    for url in _URLS:
        try:
            found = _fetch(url)
        except Exception:
            found = ""
        if found:
            break
    with _lock:
        if found:
            _state["version"] = found
        _state["checked_at"] = time.time()
        _state["running"] = False


def latest_remote_version() -> str:
    now = time.time()
    with _lock:
        stale = now - float(_state["checked_at"]) > _CACHE_SECONDS
        if stale and not _state["running"]:
            _state["running"] = True
            threading.Thread(target=_refresh, daemon=True).start()
        return str(_state["version"] or "")

"""Standalone non-Home-Assistant Chromecast backend (mDNS + static CAST_TARGETS_JSON)."""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from typing import Any

from ..config import Settings
from ..errors import CastError
from .base import Target, TargetBackend, slugify

log = logging.getLogger("cast.chromecast")


def _tcp_open(host: str, port: int = 8009, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def parse_static_targets(raw_json: str) -> list[Target]:
    """Parse CAST_TARGETS_JSON (list of objects or legacy keyed dict)."""
    if not raw_json.strip():
        return []
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        log.error("Invalid CAST_TARGETS_JSON: %s", exc)
        return []

    targets: list[Target] = []
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict) or not item.get("host"):
                continue
            name = str(item.get("name") or item.get("id") or item["host"])
            tid = str(item.get("id") or slugify(name))
            targets.append(
                Target(
                    id=tid,
                    name=name,
                    state="idle",
                    backend="chromecast",
                    extra={"host": str(item["host"]), "port": int(item.get("port") or 8009), "source": "static"},
                )
            )
    elif isinstance(data, dict):
        for key, item in data.items():
            if not isinstance(item, dict) or not item.get("host"):
                continue
            name = str(item.get("name") or key)
            targets.append(
                Target(
                    id=str(key),
                    name=name,
                    state="idle",
                    backend="chromecast",
                    extra={"host": str(item["host"]), "port": int(item.get("port") or 8009), "source": "static"},
                )
            )
    return targets


class ChromecastBackend(TargetBackend):
    """Direct Chromecast backend supporting mDNS discovery and static JSON targets."""

    name = "chromecast"

    def __init__(self, settings: Settings):
        self.settings = settings
        self._static_targets = parse_static_targets(settings.targets_json)
        self._mdns_cache: list[Target] = []
        self._mdns_cache_at: float = 0.0
        self._mdns_lock = threading.Lock()
        self._casts: dict[str, Any] = {}
        self._cast_lock = threading.Lock()

    def is_configured(self) -> bool:
        return bool(self._static_targets or self.settings.chromecast_mdns)

    def status(self) -> dict[str, Any]:
        return {
            "backend": self.name,
            "mdns_enabled": self.settings.chromecast_mdns,
            "static_targets": len(self._static_targets),
            "ha_connected": False,
        }

    def _discover_mdns(self, force: bool = False) -> list[Target]:
        if not self.settings.chromecast_mdns:
            return []
        with self._mdns_lock:
            now = time.time()
            if not force and self._mdns_cache and (now - self._mdns_cache_at) < self.settings.chromecast_mdns_ttl:
                return list(self._mdns_cache)
            discovered: list[Target] = []
            try:
                import pychromecast

                chromecasts, browser = pychromecast.get_chromecasts(
                    timeout=self.settings.chromecast_mdns_timeout
                )
                try:
                    for cc in chromecasts:
                        info = cc.cast_info
                        host = getattr(info, "host", None)
                        port = int(getattr(info, "port", 8009) or 8009)
                        name = getattr(info, "friendly_name", None) or str(host)
                        if not host:
                            continue
                        discovered.append(
                            Target(
                                id=slugify(name),
                                name=name,
                                state="idle",
                                backend=self.name,
                                model=str(getattr(info, "model_name", "") or ""),
                                extra={"host": str(host), "port": port, "source": "mdns"},
                            )
                        )
                finally:
                    try:
                        pychromecast.discovery.stop_discovery(browser)
                    except Exception:
                        pass
            except Exception as exc:
                log.warning("Chromecast mDNS discovery failed: %s", exc)
            self._mdns_cache = discovered
            self._mdns_cache_at = now
            return list(discovered)

    def list_targets(self, refresh: bool = False) -> list[Target]:
        merged: dict[str, Target] = {}
        seen_hosts: set[str] = set()

        for t in self._static_targets:
            merged[t.id] = t
            if t.extra.get("host"):
                seen_hosts.add(str(t.extra["host"]))

        for t in self._discover_mdns(force=refresh):
            host = str(t.extra.get("host") or "")
            if host and host in seen_hosts:
                continue
            if t.id not in merged:
                merged[t.id] = t
                if host:
                    seen_hosts.add(host)

        out = list(merged.values())
        out.sort(key=lambda t: (t.name.lower(), t.id.lower()))
        return out

    def _get_cast(self, target: Target):
        import pychromecast

        with self._cast_lock:
            cc = self._casts.get(target.id)
        if cc is not None:
            try:
                if cc.socket_client.is_alive():
                    return cc
            except Exception:
                pass
            try:
                cc.disconnect(timeout=2)
            except Exception:
                pass

        host = str(target.extra.get("host") or "")
        port = int(target.extra.get("port") or 8009)
        if not host or not _tcp_open(host, port, 3.0):
            raise CastError(503, "target_unreachable", f"{target.name} is off or unreachable.")
        try:
            cc = pychromecast.get_chromecast_from_host((host, port, None, None, target.name), timeout=10)
            cc.wait(timeout=15)
        except Exception as exc:
            raise CastError(503, "target_unreachable", f"Could not connect to {target.name}: {type(exc).__name__}")
        with self._cast_lock:
            self._casts[target.id] = cc
        return cc

    def play(
        self,
        target: Target,
        media_url: str,
        content_type: str,
        title: str,
        stream_type: str,
    ) -> None:
        cc = self._get_cast(target)
        mc = cc.media_controller
        try:
            mc.play_media(
                media_url,
                content_type,
                title=title or None,
                stream_type=stream_type,
            )
            mc.block_until_active(timeout=20)
        except CastError:
            raise
        except Exception as exc:
            raise CastError(502, "cast_failed", f"The TV did not start playback: {type(exc).__name__}")

    def stop(self, target: Target) -> None:
        cc = self._get_cast(target)
        try:
            cc.media_controller.stop()
            cc.quit_app()
        except Exception as exc:
            raise CastError(502, "stop_failed", f"Could not stop {target.name}: {type(exc).__name__}")

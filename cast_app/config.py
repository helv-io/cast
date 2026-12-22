"""Environment-driven application settings."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_csv(name: str) -> list[str]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class Settings:
    cast_token: str = ""
    public_url: str = "http://localhost:8080"
    backend: str = "auto"  # auto | homeassistant | chromecast
    data_dir: str = "/data"
    media_dir: str = "/tmp/cast-media"
    media_ttl: int = 21600
    live_prefill_segments: int = 6
    live_buffer_seconds: float = 8.0
    live_prefill_timeout: float = 35.0
    live_hls_time: str = "2"
    live_hls_list_size: str = "30"
    ytdlp_timeout: int = 60
    default_target: str = ""
    audio_lang: str = "original"

    # Home Assistant backend
    ha_url: str = ""
    ha_token: str = ""
    ha_target_label: str = "cast_target"
    ha_discover_all_media_players: bool = True
    ha_allowlist: list[str] = field(default_factory=list)
    ha_denylist: list[str] = field(default_factory=list)
    ha_auto_wake: bool = True
    ha_wake_timeout: float = 8.0
    ha_verify_ssl: bool = True

    # Standalone Chromecast fallback backend
    targets_json: str = ""
    chromecast_mdns: bool = True
    chromecast_mdns_ttl: int = 60
    chromecast_mdns_timeout: int = 5


def load_settings() -> Settings:
    backend = os.environ.get("CAST_BACKEND", "auto").strip().lower() or "auto"
    if backend not in ("auto", "homeassistant", "chromecast"):
        backend = "auto"
    return Settings(
        cast_token=os.environ.get("CAST_TOKEN", "").strip(),
        public_url=os.environ.get("CAST_PUBLIC_URL", "http://localhost:8080").strip().rstrip("/"),
        backend=backend,
        data_dir=os.environ.get("CAST_DATA_DIR", "/data").strip() or "/data",
        media_dir=os.environ.get("CAST_MEDIA_DIR", "/tmp/cast-media").strip() or "/tmp/cast-media",
        media_ttl=int(os.environ.get("CAST_MEDIA_TTL", "21600")),
        live_prefill_segments=int(os.environ.get("CAST_LIVE_PREFILL_SEGMENTS", "6")),
        live_prefill_timeout=float(os.environ.get("CAST_LIVE_PREFILL_TIMEOUT", "35")),
        live_hls_time=os.environ.get("CAST_LIVE_HLS_TIME", "2").strip() or "2",
        live_hls_list_size=os.environ.get("CAST_LIVE_HLS_LIST_SIZE", "30").strip() or "30",
        live_buffer_seconds=float(os.environ.get("CAST_LIVE_BUFFER_SECONDS", "8")),
        ytdlp_timeout=int(os.environ.get("CAST_YTDLP_TIMEOUT", "60")),
        default_target=(
            os.environ.get("CAST_DEFAULT_TARGET")
            or os.environ.get("CAST_DEFAULT_TV")
            or ""
        ).strip(),
        ha_url=os.environ.get("HA_URL", "").strip().rstrip("/"),
        ha_token=os.environ.get("HA_TOKEN", "").strip(),
        ha_target_label=os.environ.get("HA_TARGET_LABEL", "cast_target").strip(),
        ha_discover_all_media_players=_env_bool("HA_DISCOVER_ALL_MEDIA_PLAYERS", True),
        ha_allowlist=_env_csv("HA_ALLOWLIST"),
        ha_denylist=_env_csv("HA_DENYLIST"),
        ha_auto_wake=_env_bool("HA_AUTO_WAKE", True),
        ha_wake_timeout=float(os.environ.get("HA_WAKE_TIMEOUT", "8")),
        ha_verify_ssl=_env_bool("HA_VERIFY_SSL", True),
        audio_lang=os.environ.get("CAST_AUDIO_LANG", "original").strip() or "original",
        targets_json=(
            os.environ.get("CAST_TARGETS_JSON")
            or os.environ.get("CAST_TVS_JSON")
            or ""
        ).strip(),
        chromecast_mdns=_env_bool("CAST_CHROMECAST_MDNS", True),
        chromecast_mdns_ttl=int(os.environ.get("CAST_CHROMECAST_MDNS_TTL", "60")),
        chromecast_mdns_timeout=int(os.environ.get("CAST_CHROMECAST_MDNS_TIMEOUT", "5")),
    )

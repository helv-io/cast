"""In-memory ring buffer of recent log lines for the Live logs tab, with secret redaction."""

from __future__ import annotations

import collections
import logging
import re
import threading
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("America/New_York")
MAX_ENTRIES = 2000
MAX_MESSAGE = 2000

_REDACTED = "[redacted]"
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # key=value / key: value / "key": "value" for secret-looking keys
    (
        re.compile(
            r"(?i)([\"']?\b(?:access_token|refresh_token|id_token|token|cast_token|api_key|apikey|key|"
            r"password|passwd|pwd|secret|client_secret|code|auth|sig|signature|session)\b[\"']?\s*[=:]\s*)"
            r"([\"']?)([^\"'\s&,;}]+)"
        ),
        r"\1\2" + _REDACTED,
    ),
    # Authorization / Cookie headers
    (
        re.compile(
            r"(?i)\b(authorization|cookie|set-cookie|x-cast-token)(\s*[:=]\s*)(?:bearer\s+|basic\s+)?\S+"
        ),
        r"\1\2" + _REDACTED,
    ),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 " + _REDACTED),
    # Long-lived JWTs (Home Assistant tokens)
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}"), _REDACTED),
]


def redact(text: str) -> str:
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text


def format_time(ts: float) -> str:
    dt = datetime.fromtimestamp(ts, LOCAL_TZ)
    return dt.strftime("%Y-%m-%d %H:%M:%S.") + f"{dt.microsecond // 1000:03d} {dt.tzname()}"


class LogBuffer(logging.Handler):
    """Keeps the last MAX_ENTRIES log records. Thread safe; readers poll by sequence number."""

    def __init__(self, maxlen: int = MAX_ENTRIES):
        super().__init__(level=logging.DEBUG)
        self._entries: collections.deque[dict[str, Any]] = collections.deque(maxlen=maxlen)
        self._seq = 0
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            if record.exc_info:
                message += "\n" + logging.Formatter().formatException(record.exc_info)
        except Exception:
            message = str(record.msg)
        message = redact(message)[:MAX_MESSAGE]
        level = record.levelname.upper()
        if level == "WARN":
            level = "WARNING"
        entry: dict[str, Any] = {
            "ts": record.created,
            "time": format_time(record.created),
            "level": level,
            "levelno": record.levelno,
            "logger": record.name,
            "message": message,
        }
        with self._cond:
            self._seq += 1
            entry["seq"] = self._seq
            self._entries.append(entry)
            self._cond.notify_all()

    def since(self, after: int = 0, wait: float = 0.0) -> dict[str, Any]:
        """Entries with seq > after. Optionally wait up to wait seconds for new ones."""
        deadline = time.monotonic() + max(0.0, wait)
        with self._cond:
            while True:
                items = [e for e in self._entries if e["seq"] > after]
                if items or time.monotonic() >= deadline:
                    break
                self._cond.wait(timeout=max(0.05, deadline - time.monotonic()))
            oldest = self._entries[0]["seq"] if self._entries else self._seq + 1
            return {
                "entries": [dict(e) for e in items],
                "last_seq": self._seq,
                "oldest_seq": oldest,
                "capacity": self._entries.maxlen,
            }

    def loggers(self) -> list[str]:
        with self._lock:
            return sorted({e["logger"] for e in self._entries})


BUFFER = LogBuffer()

_CAPTURED = ("", "uvicorn", "uvicorn.error")  # uvicorn.access is left out: cast.requests already logs every request


def install(buffer: LogBuffer = BUFFER) -> None:
    """Attach the buffer to the root logger and to uvicorn's loggers (which do not propagate)."""
    root = logging.getLogger()
    if buffer not in root.handlers:
        root.addHandler(buffer)
    for name in _CAPTURED[1:]:
        # uvicorn's loggers normally do not propagate; attach only then, or lines show up twice.
        lg = logging.getLogger(name)
        if not lg.propagate and buffer not in lg.handlers:
            lg.addHandler(buffer)
    # The cast loggers get their own level so INFO request and app lines are kept even when the
    # root logger is at WARNING. DEBUG lines from cast are kept too, for the Debug filter.
    cast_logger = logging.getLogger("cast")
    if cast_logger.level == logging.NOTSET or cast_logger.level > logging.DEBUG:
        cast_logger.setLevel(logging.DEBUG)
    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        if lg.level == logging.NOTSET or lg.level > logging.INFO:
            lg.setLevel(logging.INFO)

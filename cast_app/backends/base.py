"""Base target abstraction and target matching."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from ..errors import CastError

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    return _SLUG_RE.sub("_", value.strip().lower()).strip("_")


@dataclass
class Target:
    id: str
    name: str
    state: str = "idle"
    backend: str = ""
    model: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "state": self.state,
            "backend": self.backend,
            "model": self.model,
        }


def match_target(
    targets: list[Target],
    query: str | None,
    default_target: str = "",
) -> Target:
    if not targets:
        raise CastError(
            503,
            "no_targets",
            "No cast targets are currently available. Check your backend configuration.",
        )

    raw = (query or "").strip() or default_target.strip()
    if not raw:
        return targets[0]

    q_lower = raw.lower()
    q_slug = slugify(raw)

    # 1. Exact ID match (case-insensitive)
    for t in targets:
        if t.id.lower() == q_lower:
            return t

    # 2. Exact friendly name match (case-insensitive)
    for t in targets:
        if t.name.lower() == q_lower:
            return t

    # 3. Slug match against full id, stripped media_player id, or friendly name
    for t in targets:
        short_id = t.id.split(".", 1)[1] if "." in t.id else t.id
        if q_slug and q_slug in (slugify(t.id), slugify(short_id), slugify(t.name)):
            return t

    # 4. Unique substring match on friendly name or id
    partial = [
        t for t in targets
        if q_lower in t.name.lower() or q_lower in t.id.lower()
    ]
    if len(partial) == 1:
        return partial[0]

    available = ", ".join(t.name for t in targets)
    raise CastError(
        400,
        "unknown_target",
        f"Unknown target '{raw}'. Available targets: {available}.",
    )


class TargetBackend(ABC):
    """Interface implemented by every playback target backend."""

    name: str = "base"

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if this backend has enough configuration to run."""

    @abstractmethod
    def status(self) -> dict[str, Any]:
        """Return non-secret status metadata for /healthz and /api/status."""

    @abstractmethod
    def list_targets(self, refresh: bool = False) -> list[Target]:
        """Return discovered or configured playback targets."""

    @abstractmethod
    def play(
        self,
        target: Target,
        media_url: str,
        content_type: str,
        title: str,
        stream_type: str,
    ) -> None:
        """Start playback of media_url on target."""

    @abstractmethod
    def stop(self, target: Target) -> None:
        """Stop playback on target."""

"""Detect repeated buffering on a live playback target from its reported player state."""

from __future__ import annotations

BUFFER_STEP_SECONDS = 2
MAX_LIVE_BUFFER_SECONDS = 30


def next_buffer_seconds(current: float, step: int = BUFFER_STEP_SECONDS) -> int:
    """Raise a live buffer by one step, capped at the slider maximum."""
    return int(min(MAX_LIVE_BUFFER_SECONDS, int(current) + step))


class BufferingDetector:
    """Flag repeated playing -> buffering switches after startup.

    Startup buffering (the initial buffering before and shortly after playback
    begins) is ignored for ``startup_grace`` seconds and until the target has
    reached ``playing`` at least once. After that, ``threshold`` transitions
    from playing to buffering inside ``window`` seconds count as repeated
    buffering. After a detection, nothing is reported for ``cooldown`` seconds,
    and transitions seen during the cooldown are not carried over.
    """

    def __init__(
        self,
        startup_grace: float = 20.0,
        window: float = 15.0,
        threshold: int = 3,
        cooldown: float = 45.0,
    ):
        self.startup_grace = startup_grace
        self.window = window
        self.threshold = threshold
        self.cooldown = cooldown
        self.started_at: float | None = None
        self.seen_playing = False
        self._prev: str | None = None
        self._stalls: list[float] = []
        self._cooldown_until = 0.0

    def observe(self, state: str, now: float) -> bool:
        if self.started_at is None:
            self.started_at = now
        state = (state or "").lower()
        prev = self._prev
        if state in ("playing", "buffering", "paused"):
            self._prev = state
        if state == "playing":
            self.seen_playing = True
        if state != "buffering" or prev != "playing":
            return False
        if not self.seen_playing:
            return False
        if now - self.started_at < self.startup_grace:
            return False
        if now < self._cooldown_until:
            return False
        self._stalls = [t for t in self._stalls if now - t <= self.window]
        self._stalls.append(now)
        if len(self._stalls) >= self.threshold:
            self._stalls.clear()
            self._cooldown_until = now + self.cooldown
            return True
        return False

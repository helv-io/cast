"""Domain error types."""

from __future__ import annotations


class CastError(Exception):
    """Structured HTTP-friendly application error."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

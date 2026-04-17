from __future__ import annotations


class ConfirmationConflictError(Exception):
    def __init__(self, message: str, *, code: str = "document_not_confirmable", details: list[dict] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or []


__all__ = ["ConfirmationConflictError"]

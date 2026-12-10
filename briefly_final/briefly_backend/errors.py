"""Student-safe backend exceptions."""
from __future__ import annotations


class BackendError(Exception):
    """Raise with a message that is safe to show to the student."""


class SessionExpired(BackendError):
    """Raised when a session has expired or been locked due to inactivity."""


class PasswordRequired(BackendError):
    """Raised on sign-in when the account has password login enabled."""

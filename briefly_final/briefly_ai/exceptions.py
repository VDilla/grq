"""Exception hierarchy for briefly_ai."""
from __future__ import annotations


class BrieflyAIError(Exception):
    """Base exception with a student-safe message."""


class DocumentParseError(BrieflyAIError):
    """Raised when an uploaded document cannot be parsed."""


class RateLimitError(BrieflyAIError):
    """Raised when the LLM provider rate-limits after retries."""


class LLMError(BrieflyAIError):
    """Raised when the LLM call fails or returns invalid output."""


class IntegrityViolationError(BrieflyAIError):
    """Raised when a request asks Briefly to write or rewrite academic work."""


class AudioError(BrieflyAIError):
    """Raised when voice audio is invalid or exceeds limits."""

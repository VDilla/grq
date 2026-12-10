"""Redact personal data before sending text to LLMs or storing in RAG chunks."""
from __future__ import annotations

import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Matches +94 77 123 4567, 0771234567, +44 ..., +1 ..., etc.
_PHONE_RE = re.compile(r"(?:\+94|0)?\s*7\d[\s-]?\d{3}[\s-]?\d{4}\b|\+\d{1,3}[\s-]?(?:\(?\d{2,4}\)?[\s-]?){2,4}\d{2,4}\b")
# Common university student ID formats (e.g., IT21123456, CB009876, S1234567, 2021/CS/042)
_STUDENT_ID_RE = re.compile(
    r"\b(?:IT|BM|EN|CS|CB|SE|DS|ST)\d{6,9}\b|\b20\d{2}/[A-Z]{2,5}/\d{2,5}\b|\bS\d{6,8}\b",
    re.IGNORECASE,
)


def redact_pii(text: str) -> str:
    """Replace emails, phone numbers, and student IDs with safe redaction markers."""
    if not text:
        return text
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    cleaned = _PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = _STUDENT_ID_RE.sub("[REDACTED_ID]", cleaned)
    return cleaned

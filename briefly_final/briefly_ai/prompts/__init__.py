"""Versioned prompt loader and content-hash cache key generator."""
from __future__ import annotations

import hashlib
from pathlib import Path

PROMPT_VERSION = "v1"
_PROMPT_DIR = Path(__file__).parent


def load_prompt(name: str) -> str:
    path = _PROMPT_DIR / f"{name}_{PROMPT_VERSION}.txt"
    return path.read_text(encoding="utf-8")


def content_cache_key(text: str, prompt_name: str, model: str) -> str:
    payload = f"{PROMPT_VERSION}|{prompt_name}|{model}|{text}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()

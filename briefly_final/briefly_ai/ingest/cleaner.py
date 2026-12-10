"""Text cleaning: hyphenation, repeated headers/footers, bullet normalisation, whitespace."""
from __future__ import annotations

import re
from collections import Counter

from briefly_ai.schemas import PageText

_HYPHEN_LINEBREAK_RE = re.compile(r"([A-Za-z])-\s*\n\s*([A-Za-z])")
_BULLET_RE = re.compile(r"^\s*[•●▪◦‣–—*]\s+", re.MULTILINE)
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_NL_RE = re.compile(r"\n{3,}")


def clean_page_text(text: str) -> str:
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _HYPHEN_LINEBREAK_RE.sub(r"\1\2", text)
    text = _BULLET_RE.sub("- ", text)
    lines = [_MULTI_SPACE_RE.sub(" ", ln).strip() for ln in text.split("\n")]
    out = "\n".join(lines)
    return _MULTI_NL_RE.sub("\n\n", out).strip()


def normalize_pages(pages: list[PageText]) -> list[PageText]:
    """Clean each page and strip headers/footers repeated on >= 60% of pages (when >= 3 pages)."""
    cleaned = [PageText(page=p.page, text=clean_page_text(p.text)) for p in pages]
    if len(cleaned) < 3:
        return cleaned

    first_lines = Counter()
    last_lines = Counter()
    for p in cleaned:
        lines = [ln.strip() for ln in p.text.splitlines() if ln.strip()]
        if lines:
            first_lines[lines[0]] += 1
            last_lines[lines[-1]] += 1

    threshold = max(2, int(len(cleaned) * 0.6))
    rep_headers = {k for k, v in first_lines.items() if v >= threshold and len(k) < 120}
    rep_footers = {k for k, v in last_lines.items() if v >= threshold and len(k) < 120}

    result: list[PageText] = []
    for p in cleaned:
        lines = p.text.splitlines()
        if lines and lines[0].strip() in rep_headers:
            lines = lines[1:]
        if lines and lines[-1].strip() in rep_footers:
            lines = lines[:-1]
        result.append(PageText(page=p.page, text="\n".join(lines).strip()))
    return result

"""Deterministic NLP extractors for instruction words, dates, word counts, citations, and headings."""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Optional

from dateutil import parser as dateutil_parser

_LEXICON_PATH = Path(__file__).parent / "instruction_words.json"
_LEXICON: dict[str, str] = json.loads(_LEXICON_PATH.read_text(encoding="utf-8"))

_UNRESOLVED_DATE_RE = re.compile(
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)?\s*week\s*\d{1,2}\b",
    re.IGNORECASE,
)
_DATE_CONTEXT_RE = re.compile(
    r"(?:due(?:\s+date)?|deadline|submit(?:ted|sion)?(?:\s+by|\s+on)?|hand[\s-]?in)\s*[:\-]?\s*([^\n.;]{3,55})",
    re.IGNORECASE,
)
_EXPLICIT_DATE_RE = re.compile(
    r"\b(\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s*,?\s*\d{4})?|"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?(?:\s*,?\s*\d{4})?|"
    r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\b",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"\b(20\d{2})\b")

_WORD_RANGE_RE = re.compile(
    r"\b(\d[\d,]{2,5})\s*(?:to|-|–)\s*(\d[\d,]{2,5})\s*words?\b",
    re.IGNORECASE,
)
_WORD_LIMIT_RE = re.compile(
    r"(?:word[ \t]*(?:limit|count|target|length)[ \t]*[:\-]?[ \t]*(?:approx\.?|about|around)?[ \t]*(\d[\d,]{2,5})|(\d[\d,]{2,5})[ \t-]+words?)",
    re.IGNORECASE,
)
_TOLERANCE_RE = re.compile(r"(?:\+/-|±|\+\s*/\s*-)\s*(\d{1,2})\s*%")

_FORMAT_RE = re.compile(r"\b(pdf|word\s*document|\.docx|docx|powerpoint|\.pptx|pptx|zip)\b", re.IGNORECASE)
_REF_STYLE_RE = re.compile(
    r"\b(apa(?:\s*7(?:th)?)?|harvard|ieee|mla(?:\s*9(?:th)?)?|chicago|vancouver|oscola)\b",
    re.IGNORECASE,
)
_HEADING_RE = re.compile(r"^(?:#{1,4}\s+.+|\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{2,60}|[A-Z][A-Z\s]{3,40})$", re.MULTILINE)

# Citation patterns (author-year or numeric [1])
_AUTH_YEAR_CITE_RE = re.compile(r"\([^()]*[A-Z][A-Za-z\-\']+[^()]{0,30}?(?:19|20)\d{2}[a-z]?[^()]*\)")
_NUMERIC_CITE_RE = re.compile(r"\[\d{1,3}(?:\s*[-–,]\s*\d{1,3})*\]")
_REF_LIST_RE = re.compile(r"^\s*(?:references|reference\s+list|bibliography|works\s+cited)\s*$", re.IGNORECASE | re.MULTILINE)


def extract_instruction_words(text: str, max_items: int = 8) -> list[list[str]]:
    """Return [[CapitalisedWord, plain-language meaning.], ...] from the fixed lexicon."""
    if not text:
        return []
    found: list[list[str]] = []
    seen_meanings: set[str] = set()
    # Match whole words case-insensitively in order of appearance
    for m in re.finditer(r"\b([A-Za-z]+)\b", text):
        w = m.group(1).lower()
        if w in _LEXICON:
            meaning = _LEXICON[w]
            if meaning in seen_meanings:
                continue
            seen_meanings.add(meaning)
            found.append([w.capitalize(), meaning])
            if len(found) >= max_items:
                break
    return found


def _parse_date_candidate(raw: str) -> tuple[str, Optional[str]]:
    raw_clean = re.sub(r"\s+", " ", raw).strip(" .,:;-")
    if _UNRESOLVED_DATE_RE.search(raw_clean):
        return raw_clean, None
    has_year = bool(_YEAR_RE.search(raw_clean))

    # Try dateparser if available, else dateutil
    parsed_dt = None
    try:
        import dateparser  # type: ignore

        parsed_dt = dateparser.parse(raw_clean, settings={"PREFER_DATES_FROM": "future"})
    except ImportError:
        parsed_dt = None
    except Exception:
        parsed_dt = None

    if parsed_dt is None:
        try:
            # Strip ordinal suffixes and 'of' for dateutil
            norm = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", raw_clean, flags=re.IGNORECASE)
            norm = re.sub(r"\bof\b", " ", norm, flags=re.IGNORECASE)
            parsed_dt = dateutil_parser.parse(norm, fuzzy=True, default=dateutil_parser.parse("2026-01-01"))
        except Exception:
            return raw_clean, None

    d: date = parsed_dt.date()
    disp = f"{d.day} {d:%b}" + (f" {d.year}" if has_year else "")
    return disp, (d.isoformat() if has_year else None)


def extract_due_date(text: str) -> tuple[str, Optional[str]]:
    """Return (display_due, iso_due_or_None)."""
    if not text:
        return "Not stated", None

    # 1. Search near deadline keywords first
    for m in _DATE_CONTEXT_RE.finditer(text):
        snippet = m.group(1).strip()
        if _UNRESOLVED_DATE_RE.search(snippet):
            return snippet, None
        dm = _EXPLICIT_DATE_RE.search(snippet)
        if dm:
            return _parse_date_candidate(dm.group(1))

    # 2. Check anywhere for explicit date
    dm = _EXPLICIT_DATE_RE.search(text)
    if dm:
        return _parse_date_candidate(dm.group(1))

    # 3. Check for unresolved week-based deadline
    um = _UNRESOLVED_DATE_RE.search(text)
    if um:
        return um.group(0).strip(), None

    return "Not stated", None


def extract_word_count(text: str) -> tuple[str, Optional[int]]:
    """Return (display_words, target_word_int_or_None)."""
    if not text:
        return "Not stated", None
    tol_m = _TOLERANCE_RE.search(text)
    tol_suffix = f" (±{tol_m.group(1)}%)" if tol_m else ""

    rm = _WORD_RANGE_RE.search(text)
    if rm:
        low = int(rm.group(1).replace(",", ""))
        high = int(rm.group(2).replace(",", ""))
        if 100 <= low <= high <= 50000:
            return f"{low:,}–{high:,}{tol_suffix}", high

    for m in _WORD_LIMIT_RE.finditer(text):
        val_str = m.group(1) or m.group(2)
        if val_str:
            val = int(val_str.replace(",", ""))
            if 100 <= val <= 50000:
                return f"{val:,}{tol_suffix}", val
    return "Not stated", None


def extract_submission_format(text: str) -> Optional[str]:
    m = _FORMAT_RE.search(text or "")
    return m.group(1).upper().lstrip(".") if m else None


def extract_referencing_style(text: str) -> Optional[str]:
    m = _REF_STYLE_RE.search(text or "")
    return m.group(1).strip() if m else None


def extract_headings(text: str) -> list[str]:
    if not text:
        return []
    out: list[str] = []
    for m in _HEADING_RE.finditer(text):
        h = m.group(0).lstrip("#").strip()
        if 2 <= len(h) <= 80 and h not in out:
            out.append(h)
    return out


def count_words(text: str) -> int:
    return len(re.findall(r"\b\w+(?:[-']\w+)*\b", text or ""))


def count_citations(text: str) -> tuple[int, str]:
    """Return (citation_count, detected_style: 'author-year'|'numeric'|'mixed'|'none')."""
    if not text:
        return 0, "none"
    ay = len(_AUTH_YEAR_CITE_RE.findall(text))
    num = len(_NUMERIC_CITE_RE.findall(text))
    if ay > 0 and num > 0:
        return ay + num, "mixed"
    if ay > 0:
        return ay, "author-year"
    if num > 0:
        return num, "numeric"
    return 0, "none"


def has_reference_list(text: str) -> bool:
    return bool(_REF_LIST_RE.search(text or ""))

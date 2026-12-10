"""Deterministic rubric table/line parser and largest-remainder weight normalisation."""
from __future__ import annotations

import re
from typing import Optional

_PCT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
_MARKS_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:marks?|pts?|points?|/\s*100)", re.IGNORECASE)
_LINE_CRIT_RE = re.compile(
    r"^(?:[-*•]\s*|\d+[.)]\s*)?([A-Za-z][A-Za-z0-9 &/,_-]{2,65}?)\s*(?:\(|[:\-–|])\s*(\d{1,3}(?:\.\d+)?)\s*(%|marks?|pts?|points?)?\)?",
    re.MULTILINE,
)


def normalise_weights(raw_weights: list[Optional[float]]) -> tuple[list[int], bool]:
    """Normalise weights to ints summing to exactly 100 using largest-remainder method."""
    n = len(raw_weights)
    if n == 0:
        return [], False

    valid = [w for w in raw_weights if w is not None and w > 0]
    inferred = len(valid) == 0
    if inferred:
        raw = [100.0 / n] * n
    else:
        # Fill missing items with average of known if partial, else scale
        avg = sum(valid) / len(valid)
        vals = [float(w) if (w is not None and w > 0) else avg for w in raw_weights]
        total = sum(vals)
        if total <= 0:
            raw = [100.0 / n] * n
            inferred = True
        else:
            raw = [(v / total) * 100.0 for v in vals]

    floors = [int(x) for x in raw]
    remainder = 100 - sum(floors)
    order = sorted(range(n), key=lambda i: raw[i] - floors[i], reverse=True)
    for idx in order[:remainder]:
        floors[idx] += 1
    return floors, inferred


def parse_rubric_candidates(
    text: str,
    tables: Optional[list[list[list[str]]]] = None,
) -> list[dict]:
    """Extract candidate criteria [{name, raw_weight, descriptor}] from tables or text."""
    candidates: list[dict] = []
    seen: set[str] = set()

    # 1. Prefer structured DOCX tables
    for tbl in tables or []:
        if len(tbl) < 2:
            continue
        for row in tbl[1:]:
            if not row or not row[0].strip():
                continue
            name = re.sub(r"\s+", " ", row[0]).strip(" :-")
            if len(name) < 3 or name.lower() in ("total", "criterion", "criteria"):
                continue
            row_joined = " ".join(row)
            pct_m = _PCT_RE.search(row_joined)
            mk_m = _MARKS_RE.search(row_joined)
            w: Optional[float] = None
            if pct_m:
                w = float(pct_m.group(1))
            elif mk_m:
                w = float(mk_m.group(1))
            # Strip weight from name if embedded
            clean_name = _PCT_RE.sub("", name)
            clean_name = _MARKS_RE.sub("", clean_name).strip(" ()-:")
            if not clean_name or clean_name.lower() in seen:
                continue
            seen.add(clean_name.lower())
            desc = " ".join(c for c in row[1:] if c.strip())[:400]
            candidates.append({"name": clean_name, "raw_weight": w, "descriptor": desc})

    if candidates:
        return candidates

    # 2. Fallback: regex over text lines
    for m in _LINE_CRIT_RE.finditer(text or ""):
        name = m.group(1).strip(" :-")
        if name.lower() in ("total", "due", "word limit", "word count", "note"):
            continue
        w = float(m.group(2))
        if w <= 0 or w > 100:
            continue
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        candidates.append({"name": name, "raw_weight": w, "descriptor": ""})

    return candidates

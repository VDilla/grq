"""Parse and repair JSON responses against a Pydantic v2 schema."""
from __future__ import annotations

import json
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from briefly_ai.exceptions import LLMError

T = TypeVar("T", bound=BaseModel)

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")


def _extract_json_slice(text: str) -> str:
    m = _FENCE_RE.search(text)
    if m:
        text = m.group(1)
    text = text.strip()
    start_obj = text.find("{")
    start_arr = text.find("[")
    starts = [i for i in (start_obj, start_arr) if i != -1]
    if not starts:
        return text
    start = min(starts)
    end_char = "}" if text[start] == "{" else "]"
    end = text.rfind(end_char)
    if end != -1 and end >= start:
        return text[start : end + 1]
    return text[start:]


def parse_and_repair(raw: str, schema: type[T]) -> T:
    if not raw or not raw.strip():
        raise LLMError("Empty response from AI model.")
    candidate = _extract_json_slice(raw)
    candidate = _TRAILING_COMMA_RE.sub(r"\1", candidate)
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise LLMError("The AI returned an unreadable response. Please try again.") from exc
    try:
        return schema.model_validate(data) if hasattr(schema, 'model_validate') else schema.parse_obj(data)
    except ValidationError as exc:
        raise LLMError("The AI response missed required fields. Please try again.") from exc

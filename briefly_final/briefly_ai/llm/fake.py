"""Deterministic FakeLLM for offline unit, contract, and evaluation tests."""
from __future__ import annotations

import hashlib
import math
from typing import Any, Callable, Optional, TypeVar

from pydantic import BaseModel

from briefly_ai.schemas import LLMUsage

T = TypeVar("T", bound=BaseModel)


class FakeLLM:
    def __init__(
        self,
        structured_handlers: Optional[dict[str, Callable[[str, type[BaseModel]], BaseModel]]] = None,
        transcript: str = "What is the word limit?",
        ocr_text: str = "Page 1\nWrite a 2,000 word report due 14 November 2026.",
        dims: int = 768,
        raise_on_feature: Optional[str] = None,
    ):
        self.structured_handlers = structured_handlers or {}
        self.transcript = transcript
        self.ocr_text = ocr_text
        self.dims = dims
        self.raise_on_feature = raise_on_feature
        self.calls: list[dict[str, Any]] = []

    def _check_raise(self, feature: str) -> None:
        if self.raise_on_feature == feature:
            from briefly_ai.exceptions import RateLimitError
            raise RateLimitError("Simulated rate limit")

    def generate_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        feature: str,
        model: Optional[str] = None,
        temperature: float = 0.2,
    ) -> tuple[T, LLMUsage]:
        self.calls.append({"method": "generate_structured", "feature": feature, "schema": schema.__name__})
        self._check_raise(feature)
        if feature in self.structured_handlers:
            out = self.structured_handlers[feature](prompt, schema)
            return out, LLMUsage(feature=feature, model=model or "fake-model", tokens_in=50, tokens_out=40, latency_ms=5)
        raise NotImplementedError(f"FakeLLM has no structured handler for feature={feature!r}")

    def generate_text(
        self,
        prompt: str,
        *,
        feature: str,
        model: Optional[str] = None,
        temperature: float = 0.2,
    ) -> tuple[str, LLMUsage]:
        self.calls.append({"method": "generate_text", "feature": feature})
        self._check_raise(feature)
        if feature == "ask_rewrite":
            # Return last line after 'Question:' if present
            for line in reversed(prompt.splitlines()):
                if line.lower().startswith("question:"):
                    return line.split(":", 1)[1].strip(), LLMUsage(feature=feature, model="fake-lite", latency_ms=2)
        return "Simulated response.", LLMUsage(feature=feature, model=model or "fake-model", latency_ms=5)

    def embed_texts(
        self,
        texts: list[str],
        *,
        task_type: str = "RETRIEVAL_DOCUMENT",
        feature: str = "embed",
    ) -> tuple[list[list[float]], LLMUsage]:
        self.calls.append({"method": "embed_texts", "count": len(texts), "task_type": task_type})
        vecs: list[list[float]] = []
        for t in texts:
            v = [0.0] * self.dims
            tokens = [w.strip(".,?!:;()[]\"'").lower() for w in t.split() if len(w) > 2]
            for tok in tokens:
                idx = int(hashlib.sha256(tok.encode()).hexdigest(), 16) % self.dims
                v[idx] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            vecs.append([x / norm for x in v])
        return vecs, LLMUsage(feature=feature, model="fake-embed", tokens_in=len(texts) * 10, latency_ms=2)

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        prompt: str,
        *,
        mime_type: str = "audio/wav",
        feature: str = "transcribe",
    ) -> tuple[str, LLMUsage]:
        self.calls.append({"method": "transcribe_audio", "bytes": len(audio_bytes)})
        self._check_raise(feature)
        return self.transcript, LLMUsage(feature=feature, model="fake-audio", latency_ms=5)

    def extract_pdf_multimodal(
        self,
        pdf_bytes: bytes,
        prompt: str,
        *,
        feature: str = "pdf_ocr",
    ) -> tuple[str, LLMUsage]:
        self.calls.append({"method": "extract_pdf_multimodal", "bytes": len(pdf_bytes)})
        self._check_raise(feature)
        return self.ocr_text, LLMUsage(feature=feature, model="fake-ocr", latency_ms=5)

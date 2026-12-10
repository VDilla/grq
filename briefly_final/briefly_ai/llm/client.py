"""LLM client wrappers for Gemini (google-genai) and Groq (openai/gpt-oss-120b + whisper-large-v3-turbo)."""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import time
from typing import Any, Callable, Optional, Protocol, TypeVar

from pydantic import BaseModel

from briefly_ai.config import AIConfig
from briefly_ai.exceptions import DocumentParseError, LLMError, RateLimitError
from briefly_ai.llm.json_repair import parse_and_repair
from briefly_ai.schemas import LLMUsage

T = TypeVar("T", bound=BaseModel)


class LLMClient(Protocol):

    def verify_text_model(self, model: Optional[str] = None) -> None: ...

    def generate_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        feature: str,
        model: Optional[str] = None,
        temperature: float = 0.2,
    ) -> tuple[T, LLMUsage]: ...

    def generate_text(
        self,
        prompt: str,
        *,
        feature: str,
        model: Optional[str] = None,
        temperature: float = 0.2,
    ) -> tuple[str, LLMUsage]: ...

    def embed_texts(
        self,
        texts: list[str],
        *,
        task_type: str = "RETRIEVAL_DOCUMENT",
        feature: str = "embed",
    ) -> tuple[list[list[float]], LLMUsage]: ...

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        prompt: str,
        *,
        mime_type: str = "audio/wav",
        feature: str = "transcribe",
    ) -> tuple[str, LLMUsage]: ...

    def extract_pdf_multimodal(
        self,
        pdf_bytes: bytes,
        prompt: str,
        *,
        feature: str = "pdf_ocr",
    ) -> tuple[str, LLMUsage]: ...


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [v / norm for v in vec]


def _hash_embed_texts(texts: list[str], dims: int = 768) -> list[list[float]]:
    """Deterministic L2-normalized token-hash embeddings fallback when GEMINI_API_KEY is absent."""
    vecs: list[list[float]] = []
    for t in texts:
        v = [0.0] * dims
        tokens = [w.strip(".,?!:;()[]\"'").lower() for w in t.split() if len(w) > 2]
        for tok in tokens:
            idx = int(hashlib.sha256(tok.encode()).hexdigest(), 16) % dims
            v[idx] += 1.0
        vecs.append(_l2_normalize(v))
    return vecs


def _schema_json_str(schema: type[BaseModel]) -> str:
    if hasattr(schema, "model_json_schema"):
        return json.dumps(schema.model_json_schema(), ensure_ascii=False)
    return json.dumps(schema.schema(), ensure_ascii=False)


def _extract_retry_delay_seconds(exc: Exception) -> Optional[float]:
    msg = str(exc)
    m = re.search(r"retryDelay[\"']?\s*[:=]\s*[\"']?(\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
    if m:
        return float(m.group(1))
    return None


def _is_retryable(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in ("429", "503", "resource_exhausted", "unavailable", "rate limit", "rate_limit", "timeout", "overloaded")
    )


class GeminiClient:
    """Production Gemini wrapper backed by google-genai."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        config: Optional[AIConfig] = None,
        usage_hook: Optional[Callable[[LLMUsage], None]] = None,
    ):
        from google import genai
        from google.genai import types

        self.config = config or AIConfig.from_env()
        self.usage_hook = usage_hook
        timeout_ms = int(self.config.request_timeout_s * 1000)
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )
        self._types = types

    def _record(self, usage: LLMUsage) -> None:
        if self.usage_hook:
            try:
                self.usage_hook(usage)
            except Exception:
                pass

    def _with_retry(self, fn: Callable[[], Any], *, feature: str, model: str) -> Any:
        last_exc: Optional[Exception] = None
        for attempt in range(self.config.max_retries + 1):
            t0 = time.perf_counter()
            try:
                res = fn()
                return res, int((time.perf_counter() - t0) * 1000)
            except Exception as exc:
                last_exc = exc
                if not _is_retryable(exc) or attempt >= self.config.max_retries:
                    break
                delay = _extract_retry_delay_seconds(exc)
                if delay is None:
                    delay = min(16.0, (2 ** attempt) + random.uniform(0.1, 0.7))
                time.sleep(delay)
        latency = 0
        self._record(LLMUsage(feature=feature, model=model, latency_ms=latency, status="error"))
        if last_exc and ("429" in str(last_exc) or "resource_exhausted" in str(last_exc).lower()):
            raise RateLimitError("Briefly is busy right now. Please wait a moment and try again.") from last_exc
        raise LLMError("Briefly could not complete this AI request right now. Please try again.") from last_exc

    @staticmethod
    def _tokens(resp: Any) -> tuple[int, int]:
        meta = getattr(resp, "usage_metadata", None)
        if not meta:
            return 0, 0
        return int(getattr(meta, "prompt_token_count", 0) or 0), int(getattr(meta, "candidates_token_count", 0) or 0)

    def verify_text_model(self, model: Optional[str] = None) -> None:
        mdl = model or self.config.main_model
        try:
            self._client.models.get(model=mdl)
        except Exception as exc:
            msg = str(exc).lower()
            if any(k in msg for k in ("404", "not found", "invalid", "permission", "unsupported")):
                raise LLMError(
                    f"GEMINI_MODEL '{mdl}' was rejected by the Gemini API. "
                    "Update GEMINI_MODEL in your Streamlit secrets (for example, 'gemini-3.5-flash-lite')."
                ) from exc
            # Ignore transient network errors here; feature calls have retry/fallback

    def generate_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        feature: str,
        model: Optional[str] = None,
        temperature: float = 0.2,
    ) -> tuple[T, LLMUsage]:
        mdl = model or self.config.main_model
        cfg = self._types.GenerateContentConfig(
            temperature=temperature,
            response_mime_type="application/json",
            response_schema=schema,
        )
        resp, ms = self._with_retry(
            lambda: self._client.models.generate_content(model=mdl, contents=prompt, config=cfg),
            feature=feature,
            model=mdl,
        )
        tin, tout = self._tokens(resp)
        usage = LLMUsage(feature=feature, model=mdl, tokens_in=tin, tokens_out=tout, latency_ms=ms, status="ok")
        self._record(usage)
        parsed = getattr(resp, "parsed", None)
        if isinstance(parsed, schema):
            return parsed, usage
        return parse_and_repair(getattr(resp, "text", "") or "", schema), usage

    def generate_text(
        self,
        prompt: str,
        *,
        feature: str,
        model: Optional[str] = None,
        temperature: float = 0.2,
    ) -> tuple[str, LLMUsage]:
        mdl = model or self.config.main_model
        cfg = self._types.GenerateContentConfig(temperature=temperature)
        resp, ms = self._with_retry(
            lambda: self._client.models.generate_content(model=mdl, contents=prompt, config=cfg),
            feature=feature,
            model=mdl,
        )
        tin, tout = self._tokens(resp)
        usage = LLMUsage(feature=feature, model=mdl, tokens_in=tin, tokens_out=tout, latency_ms=ms, status="ok")
        self._record(usage)
        return (getattr(resp, "text", "") or "").strip(), usage

    def embed_texts(
        self,
        texts: list[str],
        *,
        task_type: str = "RETRIEVAL_DOCUMENT",
        feature: str = "embed",
    ) -> tuple[list[list[float]], LLMUsage]:
        if not texts:
            return [], LLMUsage(feature=feature, model=self.config.embedding_model)
        mdl = self.config.embedding_model
        dims = self.config.embedding_dims
        cfg = self._types.EmbedContentConfig(task_type=task_type, output_dimensionality=dims)
        vectors: list[list[float]] = []
        total_ms = 0
        batch_size = 32
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            resp, ms = self._with_retry(
                lambda b=batch: self._client.models.embed_content(model=mdl, contents=b, config=cfg),
                feature=feature,
                model=mdl,
            )
            total_ms += ms
            for emb in resp.embeddings:
                vectors.append(_l2_normalize(list(emb.values)))
        usage = LLMUsage(feature=feature, model=mdl, tokens_in=sum(len(t.split()) for t in texts), latency_ms=total_ms, status="ok")
        self._record(usage)
        return vectors, usage

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        prompt: str,
        *,
        mime_type: str = "audio/wav",
        feature: str = "transcribe",
    ) -> tuple[str, LLMUsage]:
        mdl = self.config.speech_model
        part = self._types.Part.from_bytes(data=audio_bytes, mime_type=mime_type)
        cfg = self._types.GenerateContentConfig(temperature=0.0)
        resp, ms = self._with_retry(
            lambda: self._client.models.generate_content(model=mdl, contents=[prompt, part], config=cfg),
            feature=feature,
            model=mdl,
        )
        tin, tout = self._tokens(resp)
        usage = LLMUsage(feature=feature, model=mdl, tokens_in=tin, tokens_out=tout, latency_ms=ms, status="ok")
        self._record(usage)
        return (getattr(resp, "text", "") or "").strip(), usage

    def extract_pdf_multimodal(
        self,
        pdf_bytes: bytes,
        prompt: str,
        *,
        feature: str = "pdf_ocr",
    ) -> tuple[str, LLMUsage]:
        mdl = self.config.ocr_model
        part = self._types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf")
        cfg = self._types.GenerateContentConfig(temperature=0.0)
        resp, ms = self._with_retry(
            lambda: self._client.models.generate_content(model=mdl, contents=[prompt, part], config=cfg),
            feature=feature,
            model=mdl,
        )
        tin, tout = self._tokens(resp)
        usage = LLMUsage(feature=feature, model=mdl, tokens_in=tin, tokens_out=tout, latency_ms=ms, status="ok")
        self._record(usage)
        return (getattr(resp, "text", "") or "").strip(), usage


class GroqClient:
    """Production Groq wrapper for text (openai/gpt-oss-120b) and voice (whisper-large-v3-turbo)."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        config: Optional[AIConfig] = None,
        usage_hook: Optional[Callable[[LLMUsage], None]] = None,
    ):
        from groq import Groq

        self.config = config or AIConfig.from_env()
        self.usage_hook = usage_hook
        self._client = Groq(api_key=api_key, timeout=self.config.request_timeout_s)

    def _record(self, usage: LLMUsage) -> None:
        if self.usage_hook:
            try:
                self.usage_hook(usage)
            except Exception:
                pass

    def _resolve_model(self, model: Optional[str]) -> str:
        if not model or model.startswith("gemini"):
            return self.config.groq_model
        return model

    def _with_retry(self, fn: Callable[[], Any], *, feature: str, model: str) -> Any:
        last_exc: Optional[Exception] = None
        for attempt in range(self.config.max_retries + 1):
            t0 = time.perf_counter()
            try:
                res = fn()
                return res, int((time.perf_counter() - t0) * 1000)
            except Exception as exc:
                last_exc = exc
                if not _is_retryable(exc) or attempt >= self.config.max_retries:
                    break
                delay = min(16.0, (2 ** attempt) + random.uniform(0.1, 0.7))
                time.sleep(delay)
        self._record(LLMUsage(feature=feature, model=model, latency_ms=0, status="error"))
        if last_exc and ("429" in str(last_exc) or "rate_limit" in str(last_exc).lower()):
            raise RateLimitError("Briefly is busy right now. Please wait a moment and try again.") from last_exc
        raise LLMError("Briefly could not complete this AI request right now. Please try again.") from last_exc

    @staticmethod
    def _tokens(resp: Any) -> tuple[int, int]:
        u = getattr(resp, "usage", None)
        if not u:
            return 0, 0
        return int(getattr(u, "prompt_tokens", 0) or 0), int(getattr(u, "completion_tokens", 0) or 0)

    def verify_text_model(self, model: Optional[str] = None) -> None:
        mdl = self._resolve_model(model)
        try:
            listing = self._client.models.list()
            available = {getattr(m, "id", "") for m in (getattr(listing, "data", None) or [])}
            if available and mdl not in available:
                raise LLMError(
                    f"GROQ_MODEL '{mdl}' is not enabled for your Groq API key. "
                    "Check your allowed models in Groq Console (Limits / Models) or use e.g. 'openai/gpt-oss-120b'."
                )
        except LLMError:
            raise
        except Exception as exc:
            msg = str(exc).lower()
            if any(k in msg for k in ("401", "invalid_api_key", "invalid api key", "unauthorized")):
                raise LLMError("GROQ_API_KEY was rejected by the Groq API. Check GROQ_API_KEY in your Streamlit secrets.") from exc
            if any(k in msg for k in ("404", "not found", "invalid", "permission", "unsupported", "does not exist")):
                raise LLMError(
                    f"GROQ_MODEL '{mdl}' was rejected by the Groq API ({exc}). "
                    "Update GROQ_MODEL in your Streamlit secrets (for example, 'openai/gpt-oss-120b')."
                ) from exc
            # Ignore transient network errors here; feature calls have retry/fallback

    def generate_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        feature: str,
        model: Optional[str] = None,
        temperature: float = 0.2,
    ) -> tuple[T, LLMUsage]:
        mdl = self._resolve_model(model)
        schema_txt = _schema_json_str(schema)
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a precise JSON generator. Return ONLY a valid JSON object matching this JSON schema "
                    f"(no markdown, no explanation):\n{schema_txt}"
                ),
            },
            {"role": "user", "content": prompt},
        ]
        resp, ms = self._with_retry(
            lambda: self._client.chat.completions.create(
                model=mdl,
                messages=messages,
                temperature=temperature,
                response_format={"type": "json_object"},
            ),
            feature=feature,
            model=mdl,
        )
        tin, tout = self._tokens(resp)
        usage = LLMUsage(feature=feature, model=mdl, tokens_in=tin, tokens_out=tout, latency_ms=ms, status="ok")
        self._record(usage)
        raw = ""
        choices = getattr(resp, "choices", None) or []
        if choices:
            raw = getattr(choices[0].message, "content", "") or ""
        return parse_and_repair(raw, schema), usage

    def generate_text(
        self,
        prompt: str,
        *,
        feature: str,
        model: Optional[str] = None,
        temperature: float = 0.2,
    ) -> tuple[str, LLMUsage]:
        mdl = self._resolve_model(model)
        resp, ms = self._with_retry(
            lambda: self._client.chat.completions.create(
                model=mdl,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
            ),
            feature=feature,
            model=mdl,
        )
        tin, tout = self._tokens(resp)
        usage = LLMUsage(feature=feature, model=mdl, tokens_in=tin, tokens_out=tout, latency_ms=ms, status="ok")
        self._record(usage)
        raw = ""
        choices = getattr(resp, "choices", None) or []
        if choices:
            raw = getattr(choices[0].message, "content", "") or ""
        return raw.strip(), usage

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        prompt: str,
        *,
        mime_type: str = "audio/wav",
        feature: str = "transcribe",
    ) -> tuple[str, LLMUsage]:
        mdl = self.config.groq_speech_model
        ext = (mime_type.split("/")[-1] or "wav").split(";")[0].strip() or "wav"
        kwargs: dict[str, Any] = {
            "model": mdl,
            "file": (f"voice.{ext}", audio_bytes, mime_type),
            "response_format": "text",
        }
        if prompt:
            kwargs["prompt"] = prompt[:400]
        resp, ms = self._with_retry(
            lambda: self._client.audio.transcriptions.create(**kwargs),
            feature=feature,
            model=mdl,
        )
        text = resp if isinstance(resp, str) else (getattr(resp, "text", "") or "")
        usage = LLMUsage(feature=feature, model=mdl, latency_ms=ms, status="ok")
        self._record(usage)
        return text.strip(), usage

    def embed_texts(
        self,
        texts: list[str],
        *,
        task_type: str = "RETRIEVAL_DOCUMENT",
        feature: str = "embed",
    ) -> tuple[list[list[float]], LLMUsage]:
        if not texts:
            return [], LLMUsage(feature=feature, model="hash-embed")
        vecs = _hash_embed_texts(texts, dims=self.config.embedding_dims)
        usage = LLMUsage(feature=feature, model="hash-embed", tokens_in=sum(len(t.split()) for t in texts), status="ok")
        self._record(usage)
        return vecs, usage

    def extract_pdf_multimodal(
        self,
        pdf_bytes: bytes,
        prompt: str,
        *,
        feature: str = "pdf_ocr",
    ) -> tuple[str, LLMUsage]:
        raise DocumentParseError("Scanned PDF OCR requires GEMINI_API_KEY in Streamlit secrets.")


class HybridLLMClient:
    """Routes text & voice to Groq (when GROQ_API_KEY is set) and embeddings & PDF OCR to Gemini (when GEMINI_API_KEY is set)."""

    def __init__(
        self,
        *,
        groq_api_key: Optional[str] = None,
        gemini_api_key: Optional[str] = None,
        config: Optional[AIConfig] = None,
        usage_hook: Optional[Callable[[LLMUsage], None]] = None,
        groq_client: Optional[Any] = None,
        gemini_client: Optional[Any] = None,
    ):
        self.config = config or AIConfig.from_env()
        self.usage_hook = usage_hook
        self.groq = groq_client or (
            GroqClient(api_key=groq_api_key, config=self.config, usage_hook=usage_hook)
            if (groq_api_key or "").strip()
            else None
        )
        self.gemini = gemini_client or (
            GeminiClient(api_key=gemini_api_key, config=self.config, usage_hook=usage_hook)
            if (gemini_api_key or "").strip()
            else None
        )
        if not self.groq and not self.gemini:
            raise LLMError("Missing AI provider key: set GROQ_API_KEY or GEMINI_API_KEY in Streamlit secrets.")

    def verify_text_model(self, model: Optional[str] = None) -> None:
        if self.groq:
            self.groq.verify_text_model(model)
        elif self.gemini:
            self.gemini.verify_text_model(model)

    def generate_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        feature: str,
        model: Optional[str] = None,
        temperature: float = 0.2,
    ) -> tuple[T, LLMUsage]:
        if self.groq:
            return self.groq.generate_structured(prompt, schema, feature=feature, model=model, temperature=temperature)
        return self.gemini.generate_structured(prompt, schema, feature=feature, model=model, temperature=temperature)

    def generate_text(
        self,
        prompt: str,
        *,
        feature: str,
        model: Optional[str] = None,
        temperature: float = 0.2,
    ) -> tuple[str, LLMUsage]:
        if self.groq:
            return self.groq.generate_text(prompt, feature=feature, model=model, temperature=temperature)
        return self.gemini.generate_text(prompt, feature=feature, model=model, temperature=temperature)

    def embed_texts(
        self,
        texts: list[str],
        *,
        task_type: str = "RETRIEVAL_DOCUMENT",
        feature: str = "embed",
    ) -> tuple[list[list[float]], LLMUsage]:
        if self.gemini:
            return self.gemini.embed_texts(texts, task_type=task_type, feature=feature)
        if not texts:
            return [], LLMUsage(feature=feature, model="hash-embed")
        vecs = _hash_embed_texts(texts, dims=self.config.embedding_dims)
        usage = LLMUsage(feature=feature, model="hash-embed", tokens_in=sum(len(t.split()) for t in texts), status="ok")
        if self.usage_hook:
            try:
                self.usage_hook(usage)
            except Exception:
                pass
        return vecs, usage

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        prompt: str,
        *,
        mime_type: str = "audio/wav",
        feature: str = "transcribe",
    ) -> tuple[str, LLMUsage]:
        if self.groq:
            return self.groq.transcribe_audio(audio_bytes, prompt, mime_type=mime_type, feature=feature)
        return self.gemini.transcribe_audio(audio_bytes, prompt, mime_type=mime_type, feature=feature)

    def extract_pdf_multimodal(
        self,
        pdf_bytes: bytes,
        prompt: str,
        *,
        feature: str = "pdf_ocr",
    ) -> tuple[str, LLMUsage]:
        if self.gemini:
            return self.gemini.extract_pdf_multimodal(pdf_bytes, prompt, feature=feature)
        raise DocumentParseError("Scanned PDF OCR requires GEMINI_API_KEY in Streamlit secrets.")

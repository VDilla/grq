"""Configuration loader reading st.secrets with os.getenv fallback. Never logs secret values."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit, urlunsplit


def _get_secret(key: str, default: Optional[str] = None) -> Optional[str]:
    try:
        import streamlit as st  # type: ignore

        if key in st.secrets:
            val = st.secrets[key]
            return str(val).strip() if val is not None else default
    except Exception:
        pass
    val = os.getenv(key)
    return val.strip() if val is not None else default


def derive_direct_database_url(pooled_url: str) -> str:
    """Derive Neon direct (non-pooled) URL by removing '-pooler' from the hostname."""
    if not pooled_url:
        return ""
    parts = urlsplit(pooled_url)
    host = parts.hostname or ""
    if "-pooler" not in host:
        return pooled_url
    new_host = host.replace("-pooler", "", 1)
    netloc = parts.netloc.replace(host, new_host, 1)
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


@dataclass(frozen=True)
class BackendConfig:
    database_url: str
    database_url_direct: str
    gemini_api_key: str = ""
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_speech_model: str = "whisper-large-v3-turbo"
    main_model: str = "gemini-3.5-flash-lite"
    lite_model: str = "gemini-3.5-flash-lite"
    embedding_model: str = "gemini-embedding-001"
    speech_model: str = "gemini-3.5-flash-lite"
    ocr_model: str = "gemini-3.5-flash-lite"
    default_quota_mb: float = 50.0
    retention_chat_days: int = 90
    retention_final_days: int = 90
    ai_calls_per_user_per_day: int = 60
    ask_mode: str = "rag"

    @classmethod
    def load(
        cls,
        *,
        require_direct: bool = False,
        require_gemini: Optional[bool] = None,
        require_ai: bool = True,
    ) -> "BackendConfig":
        db_url = _get_secret("DATABASE_URL", "") or ""
        db_direct = _get_secret("DATABASE_URL_DIRECT", "") or derive_direct_database_url(db_url)
        gem_key = _get_secret("GEMINI_API_KEY", "") or ""
        groq_key = _get_secret("GROQ_API_KEY", "") or ""

        missing: list[str] = []
        if not db_url and not require_direct:
            missing.append("DATABASE_URL")
        if require_direct and not db_direct:
            missing.append("DATABASE_URL")
        if require_gemini is True and not gem_key:
            missing.append("GEMINI_API_KEY")
        elif require_ai and not (groq_key or gem_key):
            missing.append("GROQ_API_KEY or GEMINI_API_KEY")

        if missing:
            raise RuntimeError(f"Missing required secret(s): {', '.join(missing)}")

        gem_model = _get_secret("GEMINI_MODEL") or cls.main_model
        groq_model = _get_secret("GROQ_MODEL") or cls.groq_model
        groq_speech = _get_secret("GROQ_SPEECH_MODEL") or cls.groq_speech_model

        if groq_key:
            main_model = groq_model
            lite_model = groq_model
            speech_model = groq_speech
        else:
            main_model = _get_secret("GEMINI_MAIN_MODEL") or gem_model
            lite_model = _get_secret("GEMINI_LITE_MODEL") or gem_model
            speech_model = _get_secret("GEMINI_SPEECH_MODEL") or cls.speech_model

        return cls(
            database_url=db_url,
            database_url_direct=db_direct,
            gemini_api_key=gem_key,
            groq_api_key=groq_key,
            groq_model=groq_model,
            groq_speech_model=groq_speech,
            main_model=main_model,
            lite_model=lite_model,
            embedding_model=_get_secret("GEMINI_EMBEDDING_MODEL") or cls.embedding_model,
            speech_model=speech_model,
            ocr_model=gem_model,
            default_quota_mb=float(_get_secret("DEFAULT_QUOTA_MB") or cls.default_quota_mb),
            retention_chat_days=int(_get_secret("RETENTION_CHAT_DAYS") or cls.retention_chat_days),
            retention_final_days=int(_get_secret("RETENTION_FINAL_DAYS") or cls.retention_final_days),
            ai_calls_per_user_per_day=int(_get_secret("AI_CALLS_PER_USER_PER_DAY") or cls.ai_calls_per_user_per_day),
            ask_mode=(_get_secret("ASK_MODE") or cls.ask_mode).lower(),
        )

"""Configuration for briefly_ai. All Gemini and Groq model IDs live here, never hardcoded in logic."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class AIConfig:
    main_model: str = "gemini-3.5-flash-lite"
    lite_model: str = "gemini-3.5-flash-lite"
    embedding_model: str = "gemini-embedding-001"
    speech_model: str = "gemini-3.5-flash-lite"
    ocr_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_speech_model: str = "whisper-large-v3-turbo"
    embedding_dims: int = 768
    ask_mode: str = "rag"  # "rag" | "full_context"
    rag_top_k: int = 6
    rag_score_threshold: float = 0.012
    chunk_target_tokens: int = 400
    chunk_overlap_tokens: int = 50
    max_file_mb: int = 15
    max_pages: int = 80
    max_audio_bytes: int = 2 * 1024 * 1024
    max_audio_seconds: int = 60
    request_timeout_s: float = 45.0
    max_retries: int = 3

    @classmethod
    def from_env(cls) -> "AIConfig":
        gem_model = os.getenv("GEMINI_MODEL")
        groq_key = os.getenv("GROQ_API_KEY", "").strip()
        groq_model = os.getenv("GROQ_MODEL") or cls.groq_model
        groq_speech = os.getenv("GROQ_SPEECH_MODEL") or cls.groq_speech_model
        if groq_key:
            main_model = groq_model
            lite_model = groq_model
            speech_model = groq_speech
        else:
            main_model = os.getenv("GEMINI_MAIN_MODEL") or gem_model or cls.main_model
            lite_model = os.getenv("GEMINI_LITE_MODEL") or gem_model or cls.lite_model
            speech_model = os.getenv("GEMINI_SPEECH_MODEL") or cls.speech_model
        return cls(
            main_model=main_model,
            lite_model=lite_model,
            embedding_model=os.getenv("GEMINI_EMBEDDING_MODEL") or cls.embedding_model,
            speech_model=speech_model,
            ocr_model=gem_model or cls.ocr_model,
            groq_api_key=groq_key,
            groq_model=groq_model,
            groq_speech_model=groq_speech,
            embedding_dims=int(os.getenv("GEMINI_EMBEDDING_DIMS", str(cls.embedding_dims))),
            ask_mode=os.getenv("ASK_MODE", cls.ask_mode).lower(),
        )

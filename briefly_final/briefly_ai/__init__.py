"""Briefly AI: NLP, RAG, planning, voice transcription, and academic-integrity package."""

from briefly_ai.config import AIConfig
from briefly_ai.exceptions import (
    AudioError,
    BrieflyAIError,
    DocumentParseError,
    IntegrityViolationError,
    LLMError,
    RateLimitError,
)
from briefly_ai.features.ask import AskEngine
from briefly_ai.features.brief import BriefAnalyzer
from briefly_ai.features.planner import Planner
from briefly_ai.features.review import ReviewEngine
from briefly_ai.features.rubric import RubricAnalyzer
from briefly_ai.ingest.processor import DocumentProcessor
from briefly_ai.integrity.guard import IntegrityGuard
from briefly_ai.llm.client import GeminiClient, LLMClient
from briefly_ai.llm.fake import FakeLLM
from briefly_ai.rag.vector_store import PgVectorStore
from briefly_ai.speech.transcriber import Transcriber

__all__ = [
    "AIConfig",
    "AskEngine",
    "AudioError",
    "BriefAnalyzer",
    "BrieflyAIError",
    "DocumentParseError",
    "DocumentProcessor",
    "FakeLLM",
    "GeminiClient",
    "IntegrityGuard",
    "IntegrityViolationError",
    "LLMClient",
    "LLMError",
    "PgVectorStore",
    "Planner",
    "RateLimitError",
    "ReviewEngine",
    "RubricAnalyzer",
    "Transcriber",
]

from __future__ import annotations

import math
import os
import sys
import types

from pydantic import BaseModel

from briefly_ai.config import AIConfig
from briefly_ai.exceptions import DocumentParseError
from briefly_ai.llm.client import GroqClient, HybridLLMClient
from briefly_ai.schemas import LLMUsage
from briefly_backend.config import BackendConfig


class _DemoSchema(BaseModel):
    answer: str
    count: int


class _StubProvider:
    def __init__(self, name: str):
        self.name = name
        self.calls: list[str] = []

    def verify_text_model(self, model=None):
        self.calls.append("verify")

    def generate_structured(self, prompt, schema, *, feature, model=None, temperature=0.2):
        self.calls.append("generate_structured")
        return schema(answer=self.name, count=1), LLMUsage(feature=feature, model=model or self.name)

    def generate_text(self, prompt, *, feature, model=None, temperature=0.2):
        self.calls.append("generate_text")
        return self.name, LLMUsage(feature=feature, model=model or self.name)

    def embed_texts(self, texts, *, task_type="RETRIEVAL_DOCUMENT", feature="embed"):
        self.calls.append("embed_texts")
        return [[1.0] + [0.0] * 767 for _ in texts], LLMUsage(feature=feature, model="gemini-embedding-001")

    def transcribe_audio(self, audio_bytes, prompt, *, mime_type="audio/wav", feature="transcribe"):
        self.calls.append("transcribe_audio")
        return f"{self.name}:transcribed", LLMUsage(feature=feature, model="whisper-large-v3-turbo")

    def extract_pdf_multimodal(self, pdf_bytes, prompt, *, feature="pdf_ocr"):
        self.calls.append("extract_pdf_multimodal")
        return f"{self.name}:ocr", LLMUsage(feature=feature, model="gemini-3.5-flash-lite")


def test_ai_config_groq_from_env(monkeypatch=None):
    old = dict(os.environ)
    try:
        os.environ["GROQ_API_KEY"] = "gsk_test"
        os.environ["GROQ_MODEL"] = "openai/gpt-oss-120b"
        os.environ["GROQ_SPEECH_MODEL"] = "whisper-large-v3-turbo"
        cfg = AIConfig.from_env()
        assert cfg.groq_api_key == "gsk_test"
        assert cfg.main_model == "openai/gpt-oss-120b"
        assert cfg.lite_model == "openai/gpt-oss-120b"
        assert cfg.speech_model == "whisper-large-v3-turbo"
    finally:
        os.environ.clear()
        os.environ.update(old)


def test_backend_config_groq_with_and_without_gemini():
    old = dict(os.environ)
    try:
        os.environ["DATABASE_URL"] = "postgres://u:p@ep-cool-pooler.us-east-2.aws.neon.tech/neondb"
        os.environ["GROQ_API_KEY"] = "gsk_test"
        os.environ.pop("GEMINI_API_KEY", None)
        cfg = BackendConfig.load()
        assert cfg.groq_api_key == "gsk_test"
        assert cfg.main_model == "openai/gpt-oss-120b"
        assert cfg.speech_model == "whisper-large-v3-turbo"
        assert cfg.gemini_api_key == ""
    finally:
        os.environ.clear()
        os.environ.update(old)


def test_hybrid_llm_routing():
    groq_stub = _StubProvider("groq")
    gem_stub = _StubProvider("gemini")
    hybrid = HybridLLMClient(groq_client=groq_stub, gemini_client=gem_stub)

    res, _ = hybrid.generate_structured("hi", _DemoSchema, feature="brief")
    assert res.answer == "groq"
    txt, _ = hybrid.generate_text("hi", feature="ask_rewrite")
    assert txt == "groq"
    tr, _ = hybrid.transcribe_audio(b"RIFF", "transcribe")
    assert tr == "groq:transcribed"

    vecs, _ = hybrid.embed_texts(["hello world"])
    assert len(vecs) == 1 and len(vecs[0]) == 768
    ocr, _ = hybrid.extract_pdf_multimodal(b"%PDF", "ocr")
    assert ocr == "gemini:ocr"

    assert groq_stub.calls == ["generate_structured", "generate_text", "transcribe_audio"]
    assert gem_stub.calls == ["embed_texts", "extract_pdf_multimodal"]


def test_hybrid_llm_groq_only_fallbacks():
    groq_stub = _StubProvider("groq")
    hybrid = HybridLLMClient(groq_client=groq_stub, gemini_client=None)

    vecs, usage = hybrid.embed_texts(["academic essay analysis"])
    assert usage.model == "hash-embed"
    assert len(vecs) == 1 and len(vecs[0]) == 768
    norm = math.sqrt(sum(v * v for v in vecs[0]))
    assert abs(norm - 1.0) < 1e-6

    try:
        hybrid.extract_pdf_multimodal(b"%PDF", "ocr")
        assert False, "Expected DocumentParseError"
    except DocumentParseError:
        pass


def test_groq_client_sdk_calls():
    recorded = {}

    class _FakeMsg:
        content = '{"answer": "ok", "count": 2}'

    class _FakeChoice:
        message = _FakeMsg()

    class _FakeUsage:
        prompt_tokens = 12
        completion_tokens = 8

    class _FakeResp:
        choices = [_FakeChoice()]
        usage = _FakeUsage()

    class _FakeChatCompletions:
        def create(self, **kwargs):
            recorded["chat"] = kwargs
            return _FakeResp()

    class _FakeChat:
        completions = _FakeChatCompletions()

    class _FakeTranscriptions:
        def create(self, **kwargs):
            recorded["audio"] = kwargs
            return "What is the word limit?"

    class _FakeAudio:
        transcriptions = _FakeTranscriptions()

    class _FakeModelObj:
        def __init__(self, id_):
            self.id = id_

    class _FakeModels:
        def list(self):
            recorded["list"] = True
            return types.SimpleNamespace(data=[_FakeModelObj("openai/gpt-oss-120b"), _FakeModelObj("qwen/qwen3.8-27b")])

    class _FakeGroq:
        def __init__(self, api_key=None, timeout=None):
            recorded["init"] = (api_key, timeout)
            self.chat = _FakeChat()
            self.audio = _FakeAudio()
            self.models = _FakeModels()

    fake_mod = types.ModuleType("groq")
    fake_mod.Groq = _FakeGroq
    old_mod = sys.modules.get("groq")
    sys.modules["groq"] = fake_mod
    try:
        cfg = AIConfig(groq_api_key="gsk_123", main_model="openai/gpt-oss-120b", speech_model="whisper-large-v3-turbo")
        client = GroqClient(api_key="gsk_123", config=cfg)
        client.verify_text_model("gemini-3.5-flash-lite")
        assert recorded["list"] is True

        out, usage = client.generate_structured("prompt", _DemoSchema, feature="brief", model="gemini-3.5-flash-lite")
        assert out.answer == "ok" and out.count == 2
        assert recorded["chat"]["model"] == "openai/gpt-oss-120b"
        assert recorded["chat"]["response_format"] == {"type": "json_object"}
        assert usage.tokens_in == 12 and usage.tokens_out == 8

        transcript, a_usage = client.transcribe_audio(b"wavbytes", "transcribe")
        assert transcript == "What is the word limit?"
        assert recorded["audio"]["model"] == "whisper-large-v3-turbo"
        assert a_usage.model == "whisper-large-v3-turbo"
    finally:
        if old_mod is not None:
            sys.modules["groq"] = old_mod
        else:
            sys.modules.pop("groq", None)

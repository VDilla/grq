"""Batch embedding wrapper using GeminiClient."""
from __future__ import annotations

from briefly_ai.llm.client import LLMClient
from briefly_ai.schemas import DocumentChunk, LLMUsage


class Embedder:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    def embed_chunks(self, chunks: list[DocumentChunk]) -> tuple[list[list[float]], LLMUsage]:
        texts = [f"{c.section}\n{c.text}".strip() if c.section else c.text for c in chunks]
        return self.llm.embed_texts(texts, task_type="RETRIEVAL_DOCUMENT", feature="embed_docs")

    def embed_query(self, query: str) -> tuple[list[float], LLMUsage]:
        vecs, usage = self.llm.embed_texts([query], task_type="RETRIEVAL_QUERY", feature="embed_query")
        return vecs[0], usage

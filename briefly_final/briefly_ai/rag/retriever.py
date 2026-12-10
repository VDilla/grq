"""Hybrid vector + full-text RRF retriever with follow-up query rewriting."""
from __future__ import annotations

from typing import Optional

from briefly_ai.config import AIConfig
from briefly_ai.llm.client import LLMClient
from briefly_ai.prompts import load_prompt
from briefly_ai.rag.embedder import Embedder
from briefly_ai.rag.vector_store import PgVectorStore
from briefly_ai.schemas import RetrievedChunk


def rrf_fuse(
    vector_hits: list[RetrievedChunk],
    fts_hits: list[RetrievedChunk],
    *,
    k: int = 60,
    top_n: int = 6,
) -> list[RetrievedChunk]:
    """Reciprocal Rank Fusion over two ranked chunk lists."""
    scores: dict[int, float] = {}
    items: dict[int, RetrievedChunk] = {}

    for rank, item in enumerate(vector_hits, start=1):
        scores[item.id] = scores.get(item.id, 0.0) + 1.0 / (k + rank)
        items[item.id] = item
    for rank, item in enumerate(fts_hits, start=1):
        scores[item.id] = scores.get(item.id, 0.0) + 1.0 / (k + rank)
        items.setdefault(item.id, item)

    ranked_ids = sorted(scores.keys(), key=lambda cid: scores[cid], reverse=True)[:top_n]
    return [
        (items[cid].model_copy(update={"score": scores[cid]}) if hasattr(items[cid], "model_copy") else items[cid].copy(update={"score": scores[cid]}))
        for cid in ranked_ids
    ]


class HybridRetriever:
    def __init__(
        self,
        store: PgVectorStore,
        llm: LLMClient,
        config: Optional[AIConfig] = None,
    ):
        self.store = store
        self.llm = llm
        self.config = config or AIConfig.from_env()
        self.embedder = Embedder(llm)

    def rewrite_query(self, question: str, chat_history: list[dict]) -> str:
        recent = [m for m in chat_history[-6:] if m.get("text")]
        if not recent:
            return question.strip()
        hist_str = "\n".join(f"{m['role']}: {m['text'][:250]}" for m in recent)
        prompt = f"{load_prompt('ask_rewrite')}\n\nRecent chat:\n{hist_str}\n\nQuestion: {question.strip()}"
        try:
            rewritten, _ = self.llm.generate_text(
                prompt,
                feature="ask_rewrite",
                model=self.config.lite_model,
                temperature=0.0,
            )
            return rewritten.strip() or question.strip()
        except Exception:
            return question.strip()

    def retrieve(
        self,
        *,
        user_id: str,
        assignment_id: str,
        query: str,
        top_k: Optional[int] = None,
        doc_kind: Optional[str] = None,
    ) -> list[RetrievedChunk]:
        k = top_k or self.config.rag_top_k
        q_vec, _ = self.embedder.embed_query(query)
        vec_hits = self.store.search_vector(
            user_id=user_id,
            assignment_id=assignment_id,
            query_embedding=q_vec,
            top_k=max(10, k * 2),
            doc_kind=doc_kind,
        )
        fts_hits = self.store.search_fts(
            user_id=user_id,
            assignment_id=assignment_id,
            query=query,
            top_k=max(10, k * 2),
            doc_kind=doc_kind,
        )
        return rrf_fuse(vec_hits, fts_hits, top_n=k)

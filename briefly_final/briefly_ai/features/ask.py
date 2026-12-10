"""AskEngine: grounded RAG (and full_context comparison mode) with exact not-found contract."""
from __future__ import annotations

from typing import Optional

from briefly_ai.config import AIConfig
from briefly_ai.integrity.guard import IntegrityGuard
from briefly_ai.llm.client import LLMClient
from briefly_ai.prompts import load_prompt
from briefly_ai.rag.retriever import HybridRetriever
from briefly_ai.schemas import AskGroundedLLM, AskResult, RetrievedChunk

NO_ANSWER = "I cannot find this in your documents. Your lecturer is the best person to ask."

_KIND_LABELS = {
    "brief": "your assignment brief",
    "rubric": "your marking guide",
    "notes": "your class notes",
    "final": "your draft",
}


def format_source_label(chunk: RetrievedChunk) -> str:
    base = _KIND_LABELS.get(chunk.doc_kind, "your document")
    return f"{base}, page {chunk.page}"


class AskEngine:
    def __init__(
        self,
        llm: LLMClient,
        retriever: Optional[HybridRetriever] = None,
        config: Optional[AIConfig] = None,
        guard: Optional[IntegrityGuard] = None,
    ):
        self.llm = llm
        self.retriever = retriever
        self.config = config or AIConfig.from_env()
        self.guard = guard or IntegrityGuard(llm=llm, config=self.config)

    def answer(
        self,
        *,
        user_id: str,
        assignment_id: str,
        question: str,
        chat_history: Optional[list[dict]] = None,
        doc_kind: Optional[str] = None,
        full_context_docs: Optional[list[RetrievedChunk]] = None,
        mode_override: Optional[str] = None,
    ) -> AskResult:
        allowed, refusal = self.guard.check_input(question)
        if not allowed:
            return AskResult(role="no", text=refusal or NO_ANSWER, source=None)

        mode = (mode_override or self.config.ask_mode).lower()
        rewritten = question.strip()
        chunks: list[RetrievedChunk] = []

        if mode == "full_context" and full_context_docs is not None:
            chunks = full_context_docs
        elif self.retriever is not None:
            rewritten = self.retriever.rewrite_query(question, chat_history or [])
            chunks = self.retriever.retrieve(
                user_id=user_id,
                assignment_id=assignment_id,
                query=rewritten,
                top_k=self.config.rag_top_k,
                doc_kind=doc_kind,
            )
            if not chunks or max(c.score for c in chunks) < self.config.rag_score_threshold:
                return AskResult(role="no", text=NO_ANSWER, source=None, rewritten_query=rewritten)
        else:
            return AskResult(role="no", text=NO_ANSWER, source=None, rewritten_query=rewritten)

        chunk_map = {c.id: c for c in chunks}
        formatted_chunks = "\n\n".join(
            f"[Chunk {c.id} | {format_source_label(c)}]\n{c.text}" for c in chunks
        )
        prompt = (
            f"{load_prompt('ask_answer')}\n\n"
            f"Question: {rewritten}\n\n"
            f"<RETRIEVED_CHUNKS>\n{formatted_chunks}\n</RETRIEVED_CHUNKS>"
        )

        try:
            res, _ = self.llm.generate_structured(
                prompt,
                AskGroundedLLM,
                feature="ask",
                model=self.config.main_model,
                temperature=0.1,
            )
        except Exception:
            return AskResult(role="no", text=NO_ANSWER, source=None, rewritten_query=rewritten)

        valid_ids = [cid for cid in res.used_chunk_ids if cid in chunk_map]
        if not res.answerable or not valid_ids or not res.answer.strip():
            return AskResult(role="no", text=NO_ANSWER, source=None, rewritten_query=rewritten, confidence=res.confidence)

        safe_answer = self.guard.filter_output(res.answer, max_words=130)
        primary_chunk = chunk_map[valid_ids[0]]
        return AskResult(
            role="bot",
            text=safe_answer,
            source=format_source_label(primary_chunk),
            used_chunk_ids=valid_ids,
            confidence=res.confidence,
            rewritten_query=rewritten,
        )

from __future__ import annotations

from briefly_ai.config import AIConfig
from briefly_ai.features.ask import NO_ANSWER, AskEngine
from briefly_ai.features.review import ReviewEngine
from briefly_ai.llm.fake import FakeLLM
from briefly_ai.rag.retriever import HybridRetriever
from briefly_ai.schemas import AskGroundedLLM, RetrievedChunk, ReviewCriterionLLM, ReviewLLM, ReviewRequirementLLM


class _MemStore:
    def __init__(self, chunks):
        self.chunks = chunks

    def search_vector(self, *, user_id, assignment_id, query_embedding, top_k=10, doc_kind=None):
        return [c for c in self.chunks if doc_kind is None or c.doc_kind == doc_kind][:top_k]

    def search_fts(self, *, user_id, assignment_id, query, top_k=10, doc_kind=None):
        return [c for c in self.chunks if any(w in c.text.lower() for w in query.lower().split())][:top_k]


def test_ask_not_found_and_citation_validation():
    chunks = [RetrievedChunk(id=10, doc_kind="brief", page=2, section="Rules", text="Word limit is 2,000 words.", score=0.9)]

    def handler(prompt, schema):
        if "question: what is the word limit?" in prompt.lower():
            return AskGroundedLLM(answerable=True, answer="The word limit is 2,000 words.", used_chunk_ids=[10], confidence=0.9)
        # Hallucinated chunk id 999 must trigger NO_ANSWER
        return AskGroundedLLM(answerable=True, answer="Guess", used_chunk_ids=[999], confidence=0.8)

    llm = FakeLLM(structured_handlers={"ask": handler})
    eng = AskEngine(llm=llm, retriever=HybridRetriever(_MemStore(chunks), llm), config=AIConfig(rag_score_threshold=0.01))

    ok = eng.answer(user_id="u1", assignment_id="a1", question="What is the word limit?")
    assert ok.role == "bot"
    assert ok.source == "your assignment brief, page 2"

    miss = eng.answer(user_id="u1", assignment_id="a1", question="Is attendance graded?")
    assert miss.role == "no"
    assert miss.text == NO_ANSWER
    assert miss.source is None


def test_review_computes_score_in_code_and_blocks_rewrites():
    draft = "This is a sample student sentence that keeps going on for more than twelve consecutive words in the essay."
    def rev_handler(prompt, schema):
        return ReviewLLM(
            criteria=[
                ReviewCriterionLLM(name="Analysis", status="met", note="Section 2 explains the reasons clearly."),
                ReviewCriterionLLM(name="Referencing", status="part", note="You could write: better citations here."),
                ReviewCriterionLLM(name="Length", status="miss", note=draft),
            ],
            requirements=[ReviewRequirementLLM(text="Includes references", status="part")],
        )

    llm = FakeLLM(structured_handlers={"review_final": rev_handler})
    rv = ReviewEngine(llm=llm).review(
        draft_text=draft,
        brief_text="Write 2000 words",
        criteria=[
            {"name": "Analysis", "weight": 50},
            {"name": "Referencing", "weight": 30},
            {"name": "Length", "weight": 20},
        ],
    )
    # 50*1 + 30*0.5 + 20*0 = 65
    assert rv.score == 65
    assert "You could write" not in rv.criteria[1].note
    assert "more than twelve consecutive words" not in rv.criteria[2].note

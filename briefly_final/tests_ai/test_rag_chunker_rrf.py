from __future__ import annotations

from briefly_ai.rag.chunker import chunk_document
from briefly_ai.rag.retriever import rrf_fuse
from briefly_ai.schemas import PageText, ParsedDocument, RetrievedChunk


def test_chunker_preserves_page_and_tables():
    doc = ParsedDocument(
        filename="brief.pdf",
        mime_type="application/pdf",
        page_count=2,
        text="",
        pages=[
            PageText(page=1, text="# Overview\nWrite an essay on climate policy.\n\nCriterion | Weight\nThesis | 50%\nEvidence | 50%"),
            PageText(page=2, text="# Submission\nSubmit as PDF by Friday."),
        ],
    )
    chunks = chunk_document(doc, "brief", target_tokens=120, overlap_tokens=20)
    assert len(chunks) >= 2
    assert chunks[0].page == 1
    assert any("Criterion | Weight" in c.text and "Evidence | 50%" in c.text for c in chunks)
    assert any(c.page == 2 for c in chunks)


def test_rrf_fuse_combines_ranks():
    v = [
        RetrievedChunk(id=1, doc_kind="brief", page=1, section="", text="A", score=0.9),
        RetrievedChunk(id=2, doc_kind="brief", page=1, section="", text="B", score=0.8),
    ]
    f = [
        RetrievedChunk(id=2, doc_kind="brief", page=1, section="", text="B", score=0.5),
        RetrievedChunk(id=3, doc_kind="notes", page=2, section="", text="C", score=0.4),
    ]
    fused = rrf_fuse(v, f, top_n=3)
    assert fused[0].id == 2
    assert len(fused) == 3

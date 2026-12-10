from __future__ import annotations

from briefly_ai.llm.fake import FakeLLM
from briefly_ai.schemas import AskGroundedLLM, BriefSummaryLLM, CriterionGuidanceLLM, CriterionGuidanceListLLM, ReviewCriterionLLM, ReviewLLM, ReviewRequirementLLM
from briefly_backend.config import BackendConfig
from briefly_backend.facade import RealBackend
from tests_backend.conftest import FakePool


def test_real_backend_matches_frozen_payload_shapes():
    def handler(prompt: str, schema):
        if schema is BriefSummaryLLM:
            return BriefSummaryLLM(job="Analyse AI.", type="report", steps=["S1", "S2", "S3"], requirements=["2000 words"])
        if schema is CriterionGuidanceListLLM:
            return CriterionGuidanceListLLM(criteria=[CriterionGuidanceLLM(name="Analysis", top="Good.", lose="Bad.")])
        if schema is AskGroundedLLM:
            return AskGroundedLLM(answerable=True, answer="2000 words.", used_chunk_ids=[1], confidence=0.9)
        if schema is ReviewLLM:
            return ReviewLLM(
                criteria=[ReviewCriterionLLM(name="Analysis", status="met", note="Section 1 ok.")],
                requirements=[ReviewRequirementLLM(text="2000 words", status="met")],
            )
        raise NotImplementedError(schema)

    pool = FakePool()
    cfg = BackendConfig(database_url="fake", database_url_direct="fake", gemini_api_key="fake")
    be = RealBackend(pool=pool, llm=FakeLLM(structured_handlers={"explain_brief": handler, "extract_criteria": handler, "ask": handler, "review_final": handler}), config=cfg)
    be.sign_up("c@uni.edu", "Password123!", "Contract")
    a = be.create_assignment("Contract Test")
    a = be.upload_document(a.id, "brief", text="Write a 2,000 word report. Due 14 November 2026. Analysis (100%).")
    a = be.explain_brief(a.id)
    assert {"job", "type", "words", "due", "steps", "watch"}.issubset(a.summary.keys())
    a = be.update_assignment(a.id, rubric_mode="inc")
    a = be.extract_criteria(a.id)
    assert sum(c["weight"] for c in a.criteria) == 100
    assert {"name", "weight", "top", "lose"}.issubset(a.criteria[0].keys())
    a = be.make_plan(a.id)
    assert {"total_hours", "job", "stages", "sections"}.issubset(a.plan.keys())
    assert abs(sum(s["share"] for s in a.plan["stages"]) - 1.0) < 1e-6
    a = be.ask(a.id, "Word limit?")
    assert {"role", "text", "source", "audio"}.issubset(a.chat[-1].keys())
    a = be.upload_document(a.id, "final", text="My finished report draft with analysis.")
    a = be.review_final(a.id)
    assert {"score", "criteria", "requirements"}.issubset(a.review.keys())

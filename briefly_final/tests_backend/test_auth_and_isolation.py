from __future__ import annotations

from datetime import datetime, timedelta, timezone

from briefly_ai.llm.fake import FakeLLM
from briefly_ai.schemas import AskGroundedLLM, BriefSummaryLLM, CriterionGuidanceLLM, CriterionGuidanceListLLM, ReviewCriterionLLM, ReviewLLM, ReviewRequirementLLM
from briefly_backend.config import BackendConfig
from briefly_backend.errors import BackendError, SessionExpired
from briefly_backend.facade import RealBackend
from tests_backend.conftest import FakePool


def _fake_llm() -> FakeLLM:
    def handler(prompt: str, schema):
        if schema is BriefSummaryLLM:
            return BriefSummaryLLM(
                job="Write a 1,500-word report.",
                type="report",
                steps=["Read brief", "Research", "Write"],
                requirements=["1,500 words"],
            )
        if schema is CriterionGuidanceListLLM:
            return CriterionGuidanceListLLM(criteria=[CriterionGuidanceLLM(name="Analysis", top="Clear reasons.", lose="No reasons.")])
        if schema is AskGroundedLLM:
            if "question: what is the word limit?" in prompt.lower():
                return AskGroundedLLM(answerable=True, answer="The word limit is 1,500 words.", used_chunk_ids=[1], confidence=0.9)
            return AskGroundedLLM(answerable=False, answer="", used_chunk_ids=[], confidence=0.1)
        if schema is ReviewLLM:
            return ReviewLLM(
                criteria=[ReviewCriterionLLM(name="Analysis", status="met", note="Section 1 is clear.")],
                requirements=[ReviewRequirementLLM(text="1,500 words", status="part")],
            )
        raise NotImplementedError(schema)

    return FakeLLM(structured_handlers={"explain_brief": handler, "extract_criteria": handler, "ask": handler, "review_final": handler})


def test_lockout_idle_timeout_and_user_isolation():
    pool = FakePool()
    cfg = BackendConfig(database_url="fake", database_url_direct="fake", gemini_api_key="fake", default_quota_mb=10.0)
    llm = _fake_llm()

    be_a = RealBackend(pool=pool, llm=llm, config=cfg)
    be_a.sign_up("alice@uni.edu", "Password123!", "Alice", "CS")
    a = be_a.create_assignment("Alice Assignment")
    a = be_a.upload_document(a.id, "brief", text="Word limit is 1,500 words. Due 14 November 2026.")
    a = be_a.ask(a.id, "What is the word limit?")
    assert a.chat[-1]["role"] == "bot"

    # User B signs up on same pool — must NEVER see Alice's assignment, chunks, or chats
    be_b = RealBackend(pool=pool, llm=llm, config=cfg)
    be_b.sign_up("bob@uni.edu", "Password123!", "Bob", "Law")
    assert be_b.list_assignments() == []
    assert be_b.search_history("word") == []
    try:
        be_b.rename_assignment(a.id, "Hacked")
        assert False, "Bob should not rename Alice's assignment"
    except BackendError:
        pass

    # Lockout after 5 failed logins
    for _ in range(5):
        try:
            be_b.sign_in("alice@uni.edu", "wrongpass")
            assert False
        except BackendError:
            pass
    try:
        be_b.sign_in("alice@uni.edu", "Password123!")
        assert False, "Account should be locked"
    except BackendError as exc:
        assert "15 minutes" in str(exc)

    # Idle timeout raises SessionExpired
    pool.db["sessions"][0]["last_seen_at"] = datetime.now(timezone.utc) - timedelta(minutes=15)
    try:
        be_a.list_assignments()
        assert False, "Idle session should expire"
    except SessionExpired:
        pass


def test_optional_password_toggle_in_settings():
    from briefly_backend.errors import PasswordRequired

    pool = FakePool()
    cfg = BackendConfig(database_url="fake", database_url_direct="fake", gemini_api_key="fake")
    be = RealBackend(pool=pool, llm=_fake_llm(), config=cfg)

    # Sign up with email only (password OFF by default)
    be.sign_up("nopass@uni.edu", "", "NoPass", "CS")
    assert be.get_profile()["settings"]["require_password"] is False
    be.sign_out()
    assert be.sign_in("nopass@uni.edu", "") is True

    # Turn ON password in Settings -> requires setting an 8+ char password
    prof = be.set_password_enabled(True, "SecretPass123!")
    assert prof["settings"]["require_password"] is True
    be.sign_out()

    try:
        be.sign_in("nopass@uni.edu", "")
        assert False, "Expected PasswordRequired"
    except PasswordRequired:
        pass

    assert be.sign_in("nopass@uni.edu", "SecretPass123!") is True

    # Turn OFF password in Settings -> back to email-only sign in
    prof = be.set_password_enabled(False)
    assert prof["settings"]["require_password"] is False
    be.sign_out()
    assert be.sign_in("nopass@uni.edu", "") is True

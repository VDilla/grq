from __future__ import annotations

from datetime import date, timedelta

from briefly_ai.llm.fake import FakeLLM
from briefly_backend.config import BackendConfig
from briefly_backend.facade import RealBackend
from tests_backend.conftest import FakePool


def test_notification_dedupe_and_history_and_export():
    pool = FakePool()
    cfg = BackendConfig(database_url="fake", database_url_direct="fake", gemini_api_key="fake", default_quota_mb=50.0)
    be = RealBackend(pool=pool, llm=FakeLLM(), config=cfg)
    be.sign_up("s@uni.edu", "Password123!", "Sam")
    due_tmrw = (date.today() + timedelta(days=1)).isoformat()
    a = be.create_assignment("Essay 1")
    a = be.update_assignment(a.id, due=due_tmrw)
    be.history.append_message(pool.db["users"][0]["id"], a.id, role="me", text="What is the deadline?")

    # Generate twice -> must dedupe
    prof = be.get_profile()
    assigns = [a.__dict__]
    be.notifications.generate_for_user(pool.db["users"][0]["id"], settings=prof["settings"], assignments=assigns, used_mb=1.0, quota_mb=50.0)
    be.notifications.generate_for_user(pool.db["users"][0]["id"], settings=prof["settings"], assignments=assigns, used_mb=1.0, quota_mb=50.0)
    notifs = be.list_notifications()
    assert len(notifs) == 1
    assert "tomorrow" in notifs[0]["title"]

    be.mark_notifications_read()
    assert be.list_notifications()[0]["read"] is True

    hist = be.search_history("deadline")
    assert len(hist) == 1
    assert hist[0]["expires_on"]

    z = be.export_all()
    assert len(z) > 50

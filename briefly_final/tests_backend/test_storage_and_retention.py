from __future__ import annotations

from datetime import datetime, timedelta, timezone

from briefly_ai.llm.fake import FakeLLM
from briefly_backend.config import BackendConfig
from briefly_backend.errors import BackendError
from briefly_backend.facade import RealBackend
from tests_backend.conftest import FakePool


def test_quota_enforcement_and_retention_purge():
    pool = FakePool()
    cfg = BackendConfig(database_url="fake", database_url_direct="fake", gemini_api_key="fake", default_quota_mb=0.01)
    be = RealBackend(pool=pool, llm=FakeLLM(), config=cfg)
    be.sign_up("u@uni.edu", "Password123!", "User")
    a = be.create_assignment("Big Upload")

    # Exceeds 0.01 MB quota
    try:
        be.upload_document(a.id, "brief", filename="big.txt", data=b"Hello world! " * 3000)
        assert False, "Quota should be enforced"
    except BackendError as exc:
        assert "left" in str(exc).lower()

    # Retention: chat expiring in 3 days triggers warning; expired chat gets purged
    uid = pool.db["users"][0]["id"]
    now = datetime.now(timezone.utc)
    pool.db["chat_messages"].append({
        "id": "m_warn", "assignment_id": a.id, "user_id": uid, "role": "me", "text": "soon",
        "source": None, "audio_compressed": None, "audio_bytes_len": 0,
        "created_at": now - timedelta(days=87), "expires_at": now + timedelta(days=3),
    })
    pool.db["chat_messages"].append({
        "id": "m_old", "assignment_id": a.id, "user_id": uid, "role": "me", "text": "expired",
        "source": None, "audio_compressed": None, "audio_bytes_len": 0,
        "created_at": now - timedelta(days=95), "expires_at": now - timedelta(days=5),
    })
    res = be.retention.purge_expired(user_id=uid, now=now)
    assert res["chats"] == 1
    assert res["warnings"] == 1
    assert len(pool.db["chat_messages"]) == 1
    info = be.retention_info()
    assert info["chat_days"] == 90
    assert info["expiring_soon"] == 1

"""Nightly maintenance CLI: python -m briefly_backend.jobs.nightly"""
from __future__ import annotations

import logging

from briefly_backend.assignments import AssignmentService
from briefly_backend.auth import AuthService
from briefly_backend.config import BackendConfig
from briefly_backend.db import create_pool, transaction
from briefly_backend.notifications import NotificationService
from briefly_backend.retention import RetentionService
from briefly_backend.storage import StorageService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("briefly_backend.nightly")


def run_nightly() -> dict:
    cfg = BackendConfig.load(require_gemini=False)
    pool = create_pool(cfg.database_url, min_size=1, max_size=2)
    try:
        retention = RetentionService(pool, chat_days=cfg.retention_chat_days, final_days=cfg.retention_final_days)
        purged = retention.purge_expired(user_id=None)

        with transaction(pool) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM sessions WHERE expires_at <= now()")
                stale_sessions = cur.rowcount or 0
                cur.execute("SELECT id FROM users")
                user_ids = [str(r[0]) for r in cur.fetchall()]

        auth = AuthService(pool, default_quota_mb=cfg.default_quota_mb)
        assigns = AssignmentService(pool)
        storage = StorageService(pool)
        notifs = NotificationService(pool)

        for uid in user_ids:
            prof = auth.get_profile(uid)
            u_assigns = assigns.list_assignments(uid)
            used, quota = storage.storage_usage(uid)
            notifs.generate_for_user(uid, settings=prof["settings"], assignments=u_assigns, used_mb=used, quota_mb=quota)

        summary = {"purged": purged, "stale_sessions": stale_sessions, "users_processed": len(user_ids)}
        logger.info("nightly_complete %s", summary)
        return summary
    finally:
        pool.close()


if __name__ == "__main__":
    run_nightly()

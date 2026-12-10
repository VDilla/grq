"""Table-driven retention policy: 90-day chat/draft purge, 7-day warning notifications, lazy runner."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from briefly_backend.db import transaction


@dataclass(frozen=True)
class RetentionRule:
    name: str
    days: int


class RetentionService:
    def __init__(self, pool: Any, chat_days: int = 90, final_days: int = 90, read_notif_days: int = 30):
        self.pool = pool
        self.rules = {
            "chats": RetentionRule("chats", chat_days),
            "final_drafts": RetentionRule("final_drafts", final_days),
            "read_notifications": RetentionRule("read_notifications", read_notif_days),
        }

    def purge_expired(self, user_id: Optional[str] = None, now: Optional[datetime] = None) -> dict[str, int]:
        ref_now = now or datetime.now(timezone.utc)
        draft_cutoff = ref_now - timedelta(days=self.rules["final_drafts"].days)
        notif_cutoff = ref_now - timedelta(days=self.rules["read_notifications"].days)
        warn_until = ref_now + timedelta(days=7)
        counts = {"chats": 0, "final_drafts": 0, "read_notifications": 0, "warnings": 0}

        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                if user_id:
                    cur.execute("DELETE FROM chat_messages WHERE user_id = %s AND expires_at <= %s", (user_id, ref_now))
                    counts["chats"] = cur.rowcount or 0
                    cur.execute(
                        "DELETE FROM documents WHERE user_id = %s AND kind = 'final' AND created_at <= %s",
                        (user_id, draft_cutoff),
                    )
                    counts["final_drafts"] = cur.rowcount or 0
                    cur.execute(
                        "DELETE FROM notifications WHERE user_id = %s AND read_at IS NOT NULL AND read_at <= %s",
                        (user_id, notif_cutoff),
                    )
                    counts["read_notifications"] = cur.rowcount or 0
                    cur.execute(
                        """
                        SELECT COUNT(*) FROM chat_messages
                        WHERE user_id = %s AND expires_at > %s AND expires_at <= %s
                        """,
                        (user_id, ref_now, warn_until),
                    )
                    expiring = int(cur.fetchone()[0] or 0)
                    if expiring > 0:
                        cur.execute(
                            """
                            INSERT INTO notifications (id, user_id, dedupe_key, kind, ic, title, sub)
                            VALUES (%s, %s, %s, 'retention', '🗑️', %s, %s)
                            ON CONFLICT (user_id, dedupe_key) DO NOTHING
                            """,
                            (
                                str(uuid.uuid4()),
                                user_id,
                                f"chat_expire_warn:{ref_now.date().isoformat()}",
                                f"{expiring} chat message(s) expire within 7 days",
                                "Export your data in Settings if you want to keep a copy.",
                            ),
                        )
                        counts["warnings"] = cur.rowcount or 0
                else:
                    cur.execute("DELETE FROM chat_messages WHERE expires_at <= %s", (ref_now,))
                    counts["chats"] = cur.rowcount or 0
                    cur.execute("DELETE FROM documents WHERE kind = 'final' AND created_at <= %s", (draft_cutoff,))
                    counts["final_drafts"] = cur.rowcount or 0
                    cur.execute(
                        "DELETE FROM notifications WHERE read_at IS NOT NULL AND read_at <= %s",
                        (notif_cutoff,),
                    )
                    counts["read_notifications"] = cur.rowcount or 0
        return counts

    def retention_info(self, user_id: str) -> dict:
        now = datetime.now(timezone.utc)
        warn_until = now + timedelta(days=7)
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT COUNT(*) FILTER (WHERE expires_at > %s AND expires_at <= %s),
                           MIN(expires_at)
                    FROM chat_messages
                    WHERE user_id = %s
                    """,
                    (now, warn_until, user_id),
                )
                row = cur.fetchone()
        expiring_soon = int(row[0] or 0) if row else 0
        oldest = row[1].date().isoformat() if (row and row[1]) else None
        return {
            "chat_days": self.rules["chats"].days,
            "expiring_soon": expiring_soon,
            "oldest_expiry": oldest,
        }

    def run_lazy_maintenance_if_due(self, user_id: str, today: Optional[date] = None) -> bool:
        T = today or date.today()
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT last_lazy_maintenance_at FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
                if row and row[0] == T:
                    return False
                cur.execute("UPDATE users SET last_lazy_maintenance_at = %s WHERE id = %s", (T, user_id))
        self.purge_expired(user_id=user_id)
        return True

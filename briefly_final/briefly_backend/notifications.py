"""Server-side idempotent notification generator and reader."""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any, Optional

from briefly_backend.db import transaction


class NotificationService:
    def __init__(self, pool: Any):
        self.pool = pool

    def _insert_idempotent(
        self,
        cur: Any,
        *,
        user_id: str,
        dedupe_key: str,
        kind: str,
        ic: str,
        title: str,
        sub: str,
    ) -> None:
        cur.execute(
            """
            INSERT INTO notifications (id, user_id, dedupe_key, kind, ic, title, sub)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, dedupe_key) DO NOTHING
            """,
            (str(uuid.uuid4()), user_id, dedupe_key, kind, ic, title, sub),
        )

    def generate_for_user(
        self,
        user_id: str,
        *,
        settings: dict,
        assignments: list[dict],
        used_mb: float,
        quota_mb: float,
        today: Optional[date] = None,
    ) -> None:
        T = today or date.today()
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                for a in assignments:
                    aid = a["id"]
                    name = a["name"]
                    if a.get("due") and settings.get("remind", True):
                        try:
                            due_dt = date.fromisoformat(a["due"])
                            d = (due_dt - T).days
                            if d < 0:
                                self._insert_idempotent(
                                    cur,
                                    user_id=user_id,
                                    dedupe_key=f"overdue:{aid}:{T.isoformat()}",
                                    kind="due",
                                    ic="⏰",
                                    title=f"{name} is overdue",
                                    sub="Check your submission status and Step 5 review.",
                                )
                            elif d in (0, 1, 3):
                                when = "today" if d == 0 else "tomorrow" if d == 1 else f"in {d} days"
                                self._insert_idempotent(
                                    cur,
                                    user_id=user_id,
                                    dedupe_key=f"due_{d}d:{aid}:{T.isoformat()}",
                                    kind="due",
                                    ic="⏰",
                                    title=f"{name} is due {when}",
                                    sub="Check your plan in Step 3.",
                                )
                        except ValueError:
                            pass

                    if a.get("plan") and settings.get("plan", True):
                        plan = a["plan"]
                        start_str = plan.get("start_date")
                        if start_str and a.get("due"):
                            try:
                                start_dt = date.fromisoformat(start_str)
                                due_dt = date.fromisoformat(a["due"])
                                span = max(3, (due_dt - start_dt).days)
                                stages = plan.get("stages", [])
                                bars = a.get("bars") or []
                                for idx, (st_obj, bar) in enumerate(zip(stages, bars)):
                                    st_start = start_dt + timedelta(days=int(bar[0] / 100.0 * span))
                                    if st_start == T:
                                        self._insert_idempotent(
                                            cur,
                                            user_id=user_id,
                                            dedupe_key=f"plan_start:{aid}:{idx}:{T.isoformat()}",
                                            kind="plan",
                                            ic="🗓️",
                                            title=f"Start '{st_obj['name']}' for {name}",
                                            sub=f"Goal: {st_obj.get('done', 'Stay on track')}",
                                        )
                            except ValueError:
                                pass

                    if a.get("review") and settings.get("review", True):
                        self._insert_idempotent(
                            cur,
                            user_id=user_id,
                            dedupe_key=f"review_ready:{aid}:{a['review'].get('score', 0)}",
                            kind="review",
                            ic="✅",
                            title=f"Final check ready for {name}",
                            sub="Open Step 5 to see your match score.",
                        )

                if quota_mb > 0:
                    pct = used_mb / quota_mb
                    if pct >= 1.0:
                        self._insert_idempotent(
                            cur,
                            user_id=user_id,
                            dedupe_key=f"storage_full:{T.isoformat()}",
                            kind="storage",
                            ic="💾",
                            title="Your storage is full",
                            sub="Clear old drafts in Settings to upload new files.",
                        )
                    elif pct >= 0.8:
                        self._insert_idempotent(
                            cur,
                            user_id=user_id,
                            dedupe_key=f"storage_80:{T.isoformat()}",
                            kind="storage",
                            ic="💾",
                            title="Storage is over 80% full",
                            sub=f"{used_mb:g} MB of {quota_mb:g} MB used.",
                        )

                if settings.get("ann", True):
                    cur.execute(
                        "SELECT id, title, body FROM announcements WHERE active = TRUE ORDER BY created_at DESC LIMIT 5"
                    )
                    for ann_id, ann_title, ann_body in cur.fetchall():
                        self._insert_idempotent(
                            cur,
                            user_id=user_id,
                            dedupe_key=f"ann:{ann_id}",
                            kind="ann",
                            ic="📣",
                            title=ann_title,
                            sub=ann_body,
                        )

    def list_notifications(self, user_id: str, limit: int = 50) -> list[dict]:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, ic, title, sub, created_at, read_at
                    FROM notifications
                    WHERE user_id = %s
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    (user_id, max(1, min(100, limit))),
                )
                return [
                    {
                        "id": str(r[0]),
                        "ic": r[1],
                        "title": r[2],
                        "sub": r[3],
                        "created_at": r[4].isoformat() if hasattr(r[4], "isoformat") else str(r[4]),
                        "read": r[5] is not None,
                    }
                    for r in cur.fetchall()
                ]

    def mark_read(self, user_id: str, ids: Optional[list[str]] = None) -> None:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                if ids:
                    cur.execute(
                        "UPDATE notifications SET read_at = now() WHERE user_id = %s AND id = ANY(%s::uuid[])",
                        (user_id, ids),
                    )
                else:
                    cur.execute(
                        "UPDATE notifications SET read_at = now() WHERE user_id = %s AND read_at IS NULL",
                        (user_id,),
                    )

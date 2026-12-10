"""Chat persistence (including compressed audio) and full-text search_history."""
from __future__ import annotations

import uuid
import zlib
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from briefly_backend.db import transaction


class HistoryService:
    def __init__(self, pool: Any, retention_days: int = 90):
        self.pool = pool
        self.retention_days = retention_days

    def append_message(
        self,
        user_id: str,
        aid: str,
        *,
        role: str,
        text: str,
        source: Optional[str] = None,
        audio_bytes: Optional[bytes] = None,
    ) -> str:
        msg_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(days=self.retention_days)
        comp = zlib.compress(audio_bytes, level=6) if audio_bytes else None
        raw_len = len(audio_bytes) if audio_bytes else 0

        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO chat_messages
                        (id, assignment_id, user_id, role, text, source, audio_compressed, audio_bytes_len, created_at, expires_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (msg_id, aid, user_id, role, text, source, comp, raw_len, now, expires_at),
                )
        return msg_id

    def search_history(
        self,
        user_id: str,
        *,
        query: str = "",
        aid: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict]:
        q = (query or "").strip()
        sql = """
            SELECT m.assignment_id, a.name, m.id, m.role, m.text, m.created_at, m.expires_at
            FROM chat_messages m
            JOIN assignments a ON a.id = m.assignment_id
            WHERE m.user_id = %s
        """
        params: list[Any] = [user_id]
        if aid:
            sql += " AND m.assignment_id = %s"
            params.append(aid)
        if q:
            sql += " AND m.tsv @@ websearch_to_tsquery('english', %s)"
            params.append(q)
        sql += " ORDER BY m.created_at DESC LIMIT %s"
        params.append(max(1, min(100, limit)))

        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return [
                    {
                        "aid": r[0],
                        "assignment_name": r[1],
                        "message_id": str(r[2]),
                        "role": r[3],
                        "text": r[4],
                        "created_at": r[5].isoformat() if hasattr(r[5], "isoformat") else str(r[5]),
                        "expires_on": r[6].date().isoformat() if hasattr(r[6], "date") else str(r[6])[:10],
                    }
                    for r in cur.fetchall()
                ]

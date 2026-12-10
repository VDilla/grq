"""Assignment CRUD and allow-listed field updates."""
from __future__ import annotations

import json
import uuid
from typing import Any, Optional

from briefly_backend.db import transaction
from briefly_backend.errors import BackendError

_ALLOW_LISTED_FIELDS = {
    "name",
    "step",
    "brief_name",
    "rubric_name",
    "rubric_mode",
    "final_name",
    "summary",
    "criteria",
    "plan",
    "review",
    "due",
    "hours",
    "size",
    "bars",
    "checks",
}
_JSONB_FIELDS = {"summary", "criteria", "plan", "review", "bars", "checks"}


class AssignmentService:
    def __init__(self, pool: Any):
        self.pool = pool

    def _fetch_chat(self, cur: Any, user_id: str, aid: str) -> list[dict]:
        import base64
        import zlib

        cur.execute(
            """
            SELECT role, text, source, audio_compressed
            FROM chat_messages
            WHERE user_id = %s AND assignment_id = %s
            ORDER BY created_at ASC
            """,
            (user_id, aid),
        )
        out: list[dict] = []
        for role, text, source, audio_comp in cur.fetchall():
            aud_b64 = None
            if audio_comp:
                raw = zlib.decompress(bytes(audio_comp))
                aud_b64 = base64.b64encode(raw).decode("ascii")
            out.append({"role": role, "text": text, "source": source, "audio": aud_b64})
        return out

    def _row_to_dict(self, row: tuple, chat: list[dict]) -> dict:
        return {
            "id": row[0],
            "name": row[1],
            "step": row[2],
            "brief_name": row[3],
            "rubric_name": row[4],
            "rubric_mode": row[5],
            "final_name": row[6],
            "summary": row[7],
            "criteria": row[8],
            "plan": row[9],
            "review": row[10],
            "due": row[11],
            "hours": row[12],
            "size": row[13],
            "bars": row[14],
            "checks": row[15] or [False, False, False],
            "chat": chat,
        }

    def list_assignments(self, user_id: str) -> list[dict]:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, step, brief_name, rubric_name, rubric_mode, final_name,
                           summary, criteria, plan, review, due, hours, size, bars, checks
                    FROM assignments
                    WHERE user_id = %s
                    ORDER BY updated_at DESC
                    """,
                    (user_id,),
                )
                rows = cur.fetchall()
                return [self._row_to_dict(r, self._fetch_chat(cur, user_id, r[0])) for r in rows]

    def get_assignment(self, user_id: str, aid: str) -> dict:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, step, brief_name, rubric_name, rubric_mode, final_name,
                           summary, criteria, plan, review, due, hours, size, bars, checks
                    FROM assignments
                    WHERE id = %s AND user_id = %s
                    """,
                    (aid, user_id),
                )
                row = cur.fetchone()
                if not row:
                    raise BackendError("That assignment no longer exists.")
                return self._row_to_dict(row, self._fetch_chat(cur, user_id, aid))

    def create_assignment(self, user_id: str, name: str, brief_name: Optional[str] = None) -> dict:
        aid = uuid.uuid4().hex[:8]
        clean_name = (name or "").strip() or "Untitled assignment"
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO assignments (id, user_id, name, brief_name)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (aid, user_id, clean_name, brief_name),
                )
        return self.get_assignment(user_id, aid)

    def rename_assignment(self, user_id: str, aid: str, name: str) -> dict:
        return self.update_assignment(user_id, aid, name=(name or "").strip() or "Untitled assignment")

    def delete_assignment(self, user_id: str, aid: str) -> None:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM assignments WHERE id = %s AND user_id = %s", (aid, user_id))

    def update_assignment(self, user_id: str, aid: str, **fields_in: Any) -> dict:
        if "id" in fields_in:
            raise BackendError("Unknown field(s): id")
        bad = set(fields_in) - _ALLOW_LISTED_FIELDS
        if bad:
            raise BackendError(f"Unknown field(s): {', '.join(sorted(bad))}")
        if not fields_in:
            return self.get_assignment(user_id, aid)

        sets: list[str] = []
        params: list[Any] = []
        for k, v in fields_in.items():
            if k in _JSONB_FIELDS:
                sets.append(f"{k} = %s::jsonb")
                params.append(json.dumps(v) if v is not None else None)
            else:
                sets.append(f"{k} = %s")
                params.append(v)
        sets.append("updated_at = now()")
        params.extend([aid, user_id])

        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE assignments SET {', '.join(sets)} WHERE id = %s AND user_id = %s RETURNING id",
                    params,
                )
                if not cur.fetchone():
                    raise BackendError("That assignment no longer exists.")
        return self.get_assignment(user_id, aid)

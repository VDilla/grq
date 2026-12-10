"""BlobStore abstraction, zlib compression, and per-user storage quota enforcement."""
from __future__ import annotations

import zlib
from abc import ABC, abstractmethod
from typing import Any

from briefly_backend.db import transaction
from briefly_backend.errors import BackendError

_MB = 1024.0 * 1024.0
_CHUNK_EMBEDDING_OVERHEAD = 3200


class BlobStore(ABC):
    @abstractmethod
    def compress(self, raw: bytes) -> bytes: ...

    @abstractmethod
    def decompress(self, blob: bytes) -> bytes: ...


class PostgresZlibBlobStore(BlobStore):
    def compress(self, raw: bytes) -> bytes:
        return zlib.compress(raw, level=6)

    def decompress(self, blob: bytes) -> bytes:
        return zlib.decompress(blob)


class StorageService:
    def __init__(self, pool: Any, blob_store: BlobStore | None = None):
        self.pool = pool
        self.blobs = blob_store or PostgresZlibBlobStore()

    def storage_breakdown(self, user_id: str) -> dict[str, float]:
        out = {"brief": 0.0, "rubric": 0.0, "notes": 0.0, "final": 0.0, "chats": 0.0, "audio": 0.0}
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT kind,
                           COALESCE(SUM(COALESCE(octet_length(blob_compressed), 0) + octet_length(extracted_text)), 0)
                    FROM documents
                    WHERE user_id = %s
                    GROUP BY kind
                    """,
                    (user_id,),
                )
                for kind, b in cur.fetchall():
                    if kind in out:
                        out[kind] += float(b)

                cur.execute(
                    """
                    SELECT doc_kind,
                           COALESCE(SUM(octet_length(text) + %s), 0)
                    FROM document_chunks
                    WHERE user_id = %s
                    GROUP BY doc_kind
                    """,
                    (_CHUNK_EMBEDDING_OVERHEAD, user_id),
                )
                for kind, b in cur.fetchall():
                    if kind in out:
                        out[kind] += float(b)

                cur.execute(
                    """
                    SELECT COALESCE(SUM(octet_length(text)), 0),
                           COALESCE(SUM(COALESCE(octet_length(audio_compressed), 0)), 0)
                    FROM chat_messages
                    WHERE user_id = %s
                    """,
                    (user_id,),
                )
                row = cur.fetchone()
                if row:
                    out["chats"] += float(row[0] or 0)
                    out["audio"] += float(row[1] or 0)

        return {k: round(v / _MB, 3) for k, v in out.items()}

    def storage_usage(self, user_id: str) -> tuple[float, float]:
        bd = self.storage_breakdown(user_id)
        used = round(sum(bd.values()), 2)
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT quota_mb FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
                quota = float(row[0]) if row else 50.0
        return used, quota

    def enforce_quota(self, user_id: str, incoming_bytes: int) -> None:
        used, quota = self.storage_usage(user_id)
        incoming_mb = incoming_bytes / _MB
        left = max(0.0, round(quota - used, 2))
        if used + incoming_mb > quota:
            raise BackendError(
                f"You have {left:g} MB left; this upload needs {incoming_mb:.1f} MB. "
                "Clear old drafts in Settings or delete unused files."
            )

    def clear_old_drafts(self, user_id: str) -> int:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM documents
                    WHERE user_id = %s AND kind = 'final' AND is_active = FALSE
                    RETURNING id
                    """,
                    (user_id,),
                )
                removed = len(cur.fetchall())
        return removed

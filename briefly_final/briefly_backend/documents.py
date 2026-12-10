"""Document upload (idempotent by sha256), chunking + embedding, list, download, delete."""
from __future__ import annotations

import hashlib
import uuid
from typing import Any, Optional

from briefly_ai.ingest.processor import DocumentProcessor
from briefly_ai.pii import redact_pii
from briefly_ai.rag.chunker import chunk_document
from briefly_ai.rag.embedder import Embedder
from briefly_ai.rag.vector_store import PgVectorStore
from briefly_backend.assignments import AssignmentService
from briefly_backend.db import transaction
from briefly_backend.errors import BackendError
from briefly_backend.storage import StorageService

_VALID_KINDS = {"brief", "rubric", "notes", "final"}


class DocumentService:
    def __init__(
        self,
        pool: Any,
        processor: DocumentProcessor,
        embedder: Embedder,
        vector_store: PgVectorStore,
        storage: StorageService,
        assignments: AssignmentService,
    ):
        self.pool = pool
        self.processor = processor
        self.embedder = embedder
        self.vector_store = vector_store
        self.storage = storage
        self.assignments = assignments

    def upload_document(
        self,
        user_id: str,
        aid: str,
        kind: str,
        *,
        filename: Optional[str] = None,
        data: Optional[bytes] = None,
        text: Optional[str] = None,
    ) -> dict:
        if kind not in _VALID_KINDS:
            raise BackendError(f"Invalid document kind '{kind}'.")
        # Verify ownership first
        self.assignments.get_assignment(user_id, aid)

        parsed = self.processor.process(filename=filename, data=data, text=text)
        redacted_text = redact_pii(parsed.text)
        raw_bytes = data if data is not None else parsed.text.encode("utf-8")
        sha = hashlib.sha256(raw_bytes).hexdigest()

        # Idempotent check by (assignment_id, kind, sha256)
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, filename FROM documents
                    WHERE user_id = %s AND assignment_id = %s AND kind = %s AND sha256 = %s
                    """,
                    (user_id, aid, kind, sha),
                )
                existing = cur.fetchone()
                if existing:
                    return self.assignments.get_assignment(user_id, aid)

        compressed = self.storage.blobs.compress(raw_bytes)
        self.storage.enforce_quota(user_id, len(compressed) + len(redacted_text.encode("utf-8")))

        # Chunk & embed (redact each page before chunking)
        redacted_pages = [p.model_copy(update={"text": redact_pii(p.text)}) if hasattr(p, "model_copy") else p.copy(update={"text": redact_pii(p.text)}) for p in parsed.pages]
        redacted_doc = parsed.model_copy(update={"text": redacted_text, "pages": redacted_pages}) if hasattr(parsed, "model_copy") else parsed.copy(update={"text": redacted_text, "pages": redacted_pages})
        chunks = chunk_document(redacted_doc, kind)  # type: ignore[arg-type]
        embeddings, _ = self.embedder.embed_chunks(chunks)

        doc_id = str(uuid.uuid4())
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                if kind in ("brief", "rubric", "final"):
                    cur.execute(
                        "UPDATE documents SET is_active = FALSE WHERE user_id = %s AND assignment_id = %s AND kind = %s",
                        (user_id, aid, kind),
                    )
                cur.execute(
                    "SELECT COALESCE(MAX(version), 0) + 1 FROM documents WHERE user_id = %s AND assignment_id = %s AND kind = %s",
                    (user_id, aid, kind),
                )
                next_ver = int(cur.fetchone()[0])
                cur.execute(
                    """
                    INSERT INTO documents
                        (id, user_id, assignment_id, kind, filename, mime_type, size_bytes, sha256, extracted_text, page_count, blob_compressed, version, is_active)
                    VALUES
                        (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
                    """,
                    (
                        doc_id,
                        user_id,
                        aid,
                        kind,
                        parsed.filename,
                        parsed.mime_type,
                        len(raw_bytes),
                        sha,
                        redacted_text,
                        parsed.page_count,
                        compressed,
                        next_ver,
                    ),
                )

        if chunks:
            self.vector_store.upsert_chunks(
                user_id=user_id,
                assignment_id=aid,
                document_id=doc_id,
                chunks=chunks,
                embeddings=embeddings,
            )

        updates: dict[str, Any] = {}
        if kind == "brief":
            updates = {"brief_name": parsed.filename, "summary": None}
        elif kind == "rubric":
            updates = {"rubric_name": parsed.filename, "criteria": None}
        elif kind == "final":
            updates = {"final_name": parsed.filename, "review": None}
        return self.assignments.update_assignment(user_id, aid, **updates)

    def get_active_text(self, user_id: str, aid: str, kind: str) -> str:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT extracted_text FROM documents
                    WHERE user_id = %s AND assignment_id = %s AND kind = %s AND is_active = TRUE
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (user_id, aid, kind),
                )
                row = cur.fetchone()
                return row[0] if row else ""

    def list_documents(self, user_id: str, aid: str) -> list[dict]:
        self.assignments.get_assignment(user_id, aid)
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, kind, filename, size_bytes, created_at
                    FROM documents
                    WHERE user_id = %s AND assignment_id = %s
                    ORDER BY created_at DESC
                    """,
                    (user_id, aid),
                )
                return [
                    {
                        "id": str(r[0]),
                        "kind": r[1],
                        "filename": r[2],
                        "size_kb": round((r[3] or 0) / 1024.0, 1),
                        "created_at": r[4].isoformat() if hasattr(r[4], "isoformat") else str(r[4]),
                    }
                    for r in cur.fetchall()
                ]

    def download_document(self, user_id: str, doc_id: str) -> tuple[str, bytes]:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT filename, blob_compressed, extracted_text
                    FROM documents
                    WHERE id = %s AND user_id = %s
                    """,
                    (doc_id, user_id),
                )
                row = cur.fetchone()
                if not row:
                    raise BackendError("Document not found.")
                fname, blob, ext_txt = row
                if blob:
                    return fname, self.storage.blobs.decompress(bytes(blob))
                return fname, (ext_txt or "").encode("utf-8")

    def delete_document(self, user_id: str, doc_id: str) -> dict:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT assignment_id, kind, is_active FROM documents WHERE id = %s AND user_id = %s",
                    (doc_id, user_id),
                )
                row = cur.fetchone()
                if not row:
                    raise BackendError("Document not found.")
                aid, kind, is_active = row
                cur.execute("DELETE FROM documents WHERE id = %s AND user_id = %s", (doc_id, user_id))

        updates: dict[str, Any] = {}
        if is_active:
            if kind == "brief":
                updates = {"brief_name": None, "summary": None}
            elif kind == "rubric":
                updates = {"rubric_name": None, "criteria": None}
            elif kind == "final":
                updates = {"final_name": None, "review": None}
        return self.assignments.update_assignment(user_id, aid, **updates)

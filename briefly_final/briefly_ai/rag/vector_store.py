"""PgVectorStore: reads and writes ONLY document_chunks via a caller-injected connection pool."""
from __future__ import annotations

from typing import Any, Optional

from briefly_ai.schemas import DocumentChunk, RetrievedChunk


def _format_vec(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in vec) + "]"


class PgVectorStore:
    """Scoped strictly by user_id and assignment_id using parameterised SQL only."""

    def __init__(self, pool: Any):
        self.pool = pool

    def upsert_chunks(
        self,
        *,
        user_id: str,
        assignment_id: str,
        document_id: str,
        chunks: list[DocumentChunk],
        embeddings: list[list[float]],
    ) -> int:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings length mismatch")
        if not chunks:
            return 0
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM document_chunks WHERE user_id = %s AND document_id = %s",
                    (user_id, document_id),
                )
                for chunk, vec in zip(chunks, embeddings):
                    cur.execute(
                        """
                        INSERT INTO document_chunks
                            (user_id, assignment_id, document_id, ord, page, section, doc_kind, text, embedding)
                        VALUES
                            (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
                        """,
                        (
                            user_id,
                            assignment_id,
                            document_id,
                            chunk.ord,
                            chunk.page,
                            chunk.section,
                            chunk.doc_kind,
                            chunk.text,
                            _format_vec(vec),
                        ),
                    )
            conn.commit()
        return len(chunks)

    def delete_document_chunks(self, *, user_id: str, document_id: str) -> None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM document_chunks WHERE user_id = %s AND document_id = %s",
                    (user_id, document_id),
                )
            conn.commit()

    def search_vector(
        self,
        *,
        user_id: str,
        assignment_id: str,
        query_embedding: list[float],
        top_k: int = 10,
        doc_kind: Optional[str] = None,
    ) -> list[RetrievedChunk]:
        vec_lit = _format_vec(query_embedding)
        sql = """
            SELECT id, doc_kind, page, section, text,
                   1.0 - (embedding <=> %s::vector) AS score
            FROM document_chunks
            WHERE user_id = %s AND assignment_id = %s
        """
        params: list[Any] = [vec_lit, user_id, assignment_id]
        if doc_kind:
            sql += " AND doc_kind = %s"
            params.append(doc_kind)
        sql += " ORDER BY embedding <=> %s::vector ASC LIMIT %s"
        params.extend([vec_lit, top_k])

        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
        return [
            RetrievedChunk(id=r[0], doc_kind=r[1], page=r[2], section=r[3], text=r[4], score=float(r[5]))
            for r in rows
        ]

    def search_fts(
        self,
        *,
        user_id: str,
        assignment_id: str,
        query: str,
        top_k: int = 10,
        doc_kind: Optional[str] = None,
    ) -> list[RetrievedChunk]:
        sql = """
            SELECT id, doc_kind, page, section, text,
                   ts_rank_cd(tsv, websearch_to_tsquery('english', %s)) AS score
            FROM document_chunks
            WHERE user_id = %s AND assignment_id = %s
              AND tsv @@ websearch_to_tsquery('english', %s)
        """
        params: list[Any] = [query, user_id, assignment_id, query]
        if doc_kind:
            sql += " AND doc_kind = %s"
            params.append(doc_kind)
        sql += " ORDER BY score DESC LIMIT %s"
        params.append(top_k)

        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
        return [
            RetrievedChunk(id=r[0], doc_kind=r[1], page=r[2], section=r[3], text=r[4], score=float(r[5]))
            for r in rows
        ]

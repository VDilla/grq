"""Structure-aware chunker preserving headings, intact tables, page numbers, and overlap."""
from __future__ import annotations

import re
from typing import Literal

from briefly_ai.schemas import DocumentChunk, ParsedDocument

_HEADING_LINE_RE = re.compile(r"^(?:#{1,4}\s+.+|\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{2,70}|[A-Z][A-Z0-9\s\-]{3,50})$")


def _approx_tokens(text: str) -> int:
    # ~1.3 tokens per word is a fast, pure-Python estimate
    return max(1, int(len(text.split()) * 1.3))


def _is_table_block(block: str) -> bool:
    lines = [ln for ln in block.splitlines() if ln.strip()]
    return len(lines) >= 2 and sum(1 for ln in lines if "|" in ln) >= len(lines) // 2 + 1


def chunk_document(
    doc: ParsedDocument,
    doc_kind: Literal["brief", "rubric", "notes", "final"],
    *,
    target_tokens: int = 400,
    overlap_tokens: int = 50,
) -> list[DocumentChunk]:
    """Chunk a ParsedDocument into ~300-500 token chunks while keeping tables intact."""
    chunks: list[DocumentChunk] = []
    ord_idx = 0
    current_section = ""

    for page_obj in doc.pages:
        blocks = [b.strip() for b in re.split(r"\n{2,}", page_obj.text) if b.strip()]
        buf: list[str] = []
        buf_tokens = 0

        def flush_buf() -> None:
            nonlocal ord_idx, buf, buf_tokens
            if not buf:
                return
            joined = "\n\n".join(buf).strip()
            if joined:
                chunks.append(
                    DocumentChunk(
                        ord=ord_idx,
                        page=page_obj.page,
                        section=current_section,
                        doc_kind=doc_kind,
                        text=joined,
                    )
                )
                ord_idx += 1
            # Keep small overlap tail from last paragraph if not a table
            if overlap_tokens > 0 and buf and not _is_table_block(buf[-1]):
                tail_words = buf[-1].split()
                keep_words = max(0, int(overlap_tokens / 1.3))
                if keep_words > 0 and len(tail_words) > keep_words:
                    overlap_text = " ".join(tail_words[-keep_words:])
                    buf = [overlap_text]
                    buf_tokens = _approx_tokens(overlap_text)
                    return
            buf = []
            buf_tokens = 0

        for block in blocks:
            first_line = block.splitlines()[0].strip()
            if _HEADING_LINE_RE.match(first_line) and len(first_line) <= 80:
                if buf_tokens >= max(80, target_tokens // 3):
                    flush_buf()
                current_section = first_line.lstrip("#").strip()

            b_tokens = _approx_tokens(block)
            if _is_table_block(block):
                # Keep table block intact
                if buf_tokens + b_tokens > target_tokens and buf:
                    flush_buf()
                buf.append(block)
                buf_tokens += b_tokens
                if buf_tokens >= target_tokens:
                    flush_buf()
                continue

            if b_tokens > target_tokens:
                # Split oversized paragraph by sentences/words
                words = block.split()
                step = max(80, int(target_tokens / 1.3))
                ov = max(10, int(overlap_tokens / 1.3))
                start = 0
                while start < len(words):
                    piece = " ".join(words[start : start + step])
                    if buf_tokens + _approx_tokens(piece) > target_tokens and buf:
                        flush_buf()
                    buf.append(piece)
                    buf_tokens += _approx_tokens(piece)
                    flush_buf()
                    start += max(1, step - ov)
                continue

            if buf_tokens + b_tokens > target_tokens and buf:
                flush_buf()
            buf.append(block)
            buf_tokens += b_tokens

        # Flush remaining at page boundary so page metadata stays accurate
        if buf:
            # Avoid duplicating overlap across page boundaries
            joined = "\n\n".join(buf).strip()
            if joined:
                chunks.append(
                    DocumentChunk(
                        ord=ord_idx,
                        page=page_obj.page,
                        section=current_section,
                        doc_kind=doc_kind,
                        text=joined,
                    )
                )
                ord_idx += 1

    return chunks

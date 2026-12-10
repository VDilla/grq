"""DocumentProcessor for PDF, DOCX (including tables), TXT, and pasted text."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Optional

from briefly_ai.config import AIConfig
from briefly_ai.exceptions import DocumentParseError
from briefly_ai.ingest.cleaner import clean_page_text, normalize_pages
from briefly_ai.llm.client import LLMClient
from briefly_ai.schemas import PageText, ParsedDocument

_SCANNED_OCR_PROMPT = (
    "Extract all readable text from this PDF page by page. "
    "Prefix each page with '--- PAGE N ---'. Preserve headings and tables cleanly."
)


class DocumentProcessor:
    def __init__(self, config: Optional[AIConfig] = None, llm: Optional[LLMClient] = None):
        self.config = config or AIConfig.from_env()
        self.llm = llm

    def process(
        self,
        *,
        filename: Optional[str] = None,
        data: Optional[bytes] = None,
        text: Optional[str] = None,
    ) -> ParsedDocument:
        if text is not None and data is None:
            cleaned = clean_page_text(text)
            if not cleaned:
                raise DocumentParseError("Please paste some text before saving.")
            return ParsedDocument(
                filename=filename or "Pasted text",
                mime_type="text/plain",
                page_count=1,
                text=cleaned,
                pages=[PageText(page=1, text=cleaned)],
            )

        if data is None:
            raise DocumentParseError("No file or text was provided.")

        max_bytes = self.config.max_file_mb * 1024 * 1024
        if len(data) > max_bytes:
            raise DocumentParseError(f"This file is larger than the {self.config.max_file_mb} MB limit.")
        if len(data) == 0:
            raise DocumentParseError("This file appears to be empty.")

        fname = filename or "document"
        ext = Path(fname).suffix.lower()

        if ext == ".pdf":
            return self._parse_pdf(fname, data)
        if ext in (".docx",):
            return self._parse_docx(fname, data)
        if ext == ".doc":
            raise DocumentParseError("Legacy .doc files are not supported. Please save as .docx or .pdf.")
        if ext in (".txt", ".md"):
            try:
                decoded = data.decode("utf-8")
            except UnicodeDecodeError:
                decoded = data.decode("latin-1", errors="replace")
            cleaned = clean_page_text(decoded)
            if not cleaned:
                raise DocumentParseError("This text file appears to be empty.")
            return ParsedDocument(
                filename=fname,
                mime_type="text/plain",
                page_count=1,
                text=cleaned,
                pages=[PageText(page=1, text=cleaned)],
            )
        raise DocumentParseError(f"Unsupported file type '{ext or 'unknown'}'. Please upload a PDF, DOCX, or TXT file.")

    def _parse_pdf(self, filename: str, data: bytes) -> ParsedDocument:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            reader = PdfReader(io.BytesIO(data))
        except PdfReadError as exc:
            raise DocumentParseError("This PDF file is corrupted or unreadable.") from exc
        except Exception as exc:
            raise DocumentParseError("Could not open this PDF file.") from exc

        if reader.is_encrypted:
            raise DocumentParseError("This PDF is password-protected. Please upload an unlocked PDF.")

        n_pages = len(reader.pages)
        if n_pages == 0:
            raise DocumentParseError("This PDF has no pages.")
        if n_pages > self.config.max_pages:
            raise DocumentParseError(f"This PDF has {n_pages} pages, above the {self.config.max_pages}-page limit.")

        raw_pages: list[PageText] = []
        for idx, page in enumerate(reader.pages, 1):
            try:
                txt = page.extract_text() or ""
            except Exception:
                txt = ""
            raw_pages.append(PageText(page=idx, text=txt))

        pages = normalize_pages(raw_pages)
        avg_chars = sum(len(p.text) for p in pages) / max(1, len(pages))
        used_ocr = False

        if avg_chars < 30:
            if self.llm is None:
                raise DocumentParseError(
                    "This PDF looks like a scanned image with no selectable text."
                )
            ocr_text, _ = self.llm.extract_pdf_multimodal(data, _SCANNED_OCR_PROMPT)
            cleaned_ocr = clean_page_text(ocr_text)
            if not cleaned_ocr:
                raise DocumentParseError("Could not read any text from this scanned PDF.")
            pages = [PageText(page=1, text=cleaned_ocr)]
            used_ocr = True

        full_text = "\n\n".join(p.text for p in pages if p.text).strip()
        if not full_text:
            raise DocumentParseError("No readable text was found in this PDF.")

        return ParsedDocument(
            filename=filename,
            mime_type="application/pdf",
            page_count=n_pages,
            text=full_text,
            pages=pages,
            used_ocr_fallback=used_ocr,
        )

    def _parse_docx(self, filename: str, data: bytes) -> ParsedDocument:
        from docx import Document

        try:
            doc = Document(io.BytesIO(data))
        except Exception as exc:
            raise DocumentParseError("This Word (.docx) file is corrupted or unreadable.") from exc

        parts: list[str] = []
        for para in doc.paragraphs:
            t = para.text.strip()
            if t:
                parts.append(t)

        tables: list[list[list[str]]] = []
        for tbl in doc.tables:
            rows_data: list[list[str]] = []
            for row in tbl.rows:
                cells = [clean_page_text(c.text) for c in row.cells]
                if any(cells):
                    rows_data.append(cells)
                    parts.append(" | ".join(cells))
            if rows_data:
                tables.append(rows_data)

        full_text = clean_page_text("\n".join(parts))
        if not full_text:
            raise DocumentParseError("This Word document appears to be empty.")

        # DOCX has no fixed page breaks in XML; estimate ~350 words/page for citation labels
        words = full_text.split()
        page_size = 350
        pages: list[PageText] = []
        if len(words) <= page_size:
            pages.append(PageText(page=1, text=full_text))
        else:
            for i in range(0, len(words), page_size):
                pages.append(PageText(page=(i // page_size) + 1, text=" ".join(words[i : i + page_size])))

        return ParsedDocument(
            filename=filename,
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            page_count=len(pages),
            text=full_text,
            pages=pages,
            tables=tables,
        )

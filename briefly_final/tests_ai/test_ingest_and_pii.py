from __future__ import annotations

import io
from docx import Document

from briefly_ai.exceptions import DocumentParseError
from briefly_ai.ingest.processor import DocumentProcessor
from briefly_ai.llm.fake import FakeLLM
from briefly_ai.pii import redact_pii


def test_pii_redaction_emails_phones_student_ids():
    txt = "Contact silva@uni.edu or +94 77 123 4567 or 0771234567. Student IT21123456 / 2021/CS/042."
    out = redact_pii(txt)
    assert "silva@uni.edu" not in out
    assert "123 4567" not in out
    assert "0771234567" not in out
    assert "IT21123456" not in out
    assert "2021/CS/042" not in out
    assert "[REDACTED_EMAIL]" in out
    assert "[REDACTED_PHONE]" in out
    assert "[REDACTED_ID]" in out


def test_docx_table_extraction():
    doc = Document()
    doc.add_paragraph("Assignment Rubric")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Criterion"
    tbl.cell(0, 1).text = "Weight"
    tbl.cell(1, 0).text = "Analysis"
    tbl.cell(1, 1).text = "40%"
    buf = io.BytesIO()
    doc.save(buf)

    parsed = DocumentProcessor().process(filename="rubric.docx", data=buf.getvalue())
    assert parsed.tables
    assert parsed.tables[0][1] == ["Analysis", "40%"]


def test_unsupported_or_empty_raises_friendly_error():
    proc = DocumentProcessor(llm=FakeLLM())
    for kwargs in [
        {"filename": "bad.exe", "data": b"123"},
        {"filename": "empty.txt", "data": b""},
        {"text": "   "},
    ]:
        try:
            proc.process(**kwargs)
            assert False, f"Expected DocumentParseError for {kwargs}"
        except DocumentParseError:
            pass

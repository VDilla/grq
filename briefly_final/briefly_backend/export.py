"""Per-user ZIP export: JSON + Markdown summaries, chat history Markdown, and original files."""
from __future__ import annotations

import io
import json
import re
import zipfile
from typing import Any

from briefly_backend.assignments import AssignmentService
from briefly_backend.db import transaction
from briefly_backend.storage import StorageService


def _safe_slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "assignment"


class ExportService:
    def __init__(self, pool: Any, assignments: AssignmentService, storage: StorageService):
        self.pool = pool
        self.assignments = assignments
        self.storage = storage

    def export_user_zip(self, user_id: str) -> bytes:
        items = self.assignments.list_assignments(user_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for a in items:
                slug = f"{_safe_slug(a['name'])}_{a['id']}"
                zf.writestr(f"{slug}/assignment.json", json.dumps(a, indent=2))

                md_lines = [f"# {a['name']}", f"- Due: {a.get('due') or 'Not set'}", f"- Size: {a.get('size')}"]
                if a.get("summary"):
                    md_lines += ["", "## Brief Summary", f"**Job:** {a['summary'].get('job', '')}"]
                if a.get("criteria"):
                    md_lines += ["", "## Marking Criteria"] + [
                        f"- **{c['name']} ({c['weight']}%)**: {c['top']}" for c in a["criteria"]
                    ]
                if a.get("review"):
                    md_lines += ["", f"## Review Score: {a['review'].get('score', 0)}%"]
                zf.writestr(f"{slug}/summary.md", "\n".join(md_lines))

                chat_lines = [f"# Chat History: {a['name']}", ""]
                for m in a.get("chat", []):
                    src = f" *(From: {m['source']})*" if m.get("source") else ""
                    chat_lines.append(f"**{m['role']}:** {m['text']}{src}")
                zf.writestr(f"{slug}/chat_history.md", "\n".join(chat_lines))

            # Original files
            with transaction(self.pool) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT assignment_id, kind, filename, blob_compressed, extracted_text
                        FROM documents
                        WHERE user_id = %s
                        ORDER BY created_at ASC
                        """,
                        (user_id,),
                    )
                    for aid, kind, fname, blob, ext_txt in cur.fetchall():
                        raw = self.storage.blobs.decompress(bytes(blob)) if blob else (ext_txt or "").encode("utf-8")
                        zf.writestr(f"files/{aid}/{kind}_{fname}", raw)
        return buf.getvalue()

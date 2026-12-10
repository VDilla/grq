"""In-memory FakePool emulating the Postgres tables used by briefly_backend for offline tests."""
from __future__ import annotations

import json
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Ensure both briefly_backend/src and briefly_ai/src are importable
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
AI_SRC = ROOT.parent / "briefly_ai" / "src"
if AI_SRC.exists():
    sys.path.insert(0, str(AI_SRC))


class FakeCursor:
    def __init__(self, db: dict[str, list[dict]]):
        self.db = db
        self._rows: list[tuple] = []
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def execute(self, sql: str, params: Any = ()) -> None:
        s = " ".join(sql.split())
        p = list(params) if isinstance(params, (list, tuple)) else [params]
        self._rows = []
        self.rowcount = 0

        # --- users ---
        if s.startswith("SELECT id FROM users WHERE email ="):
            self._rows = [(u["id"],) for u in self.db["users"] if u["email"] == p[0]]
        elif s.startswith("INSERT INTO users"):
            self.db["users"].append({
                "id": p[0], "email": p[1], "password_hash": p[2], "require_password": bool(p[3]), "name": p[4], "course": p[5],
                "settings": json.loads(p[6]), "quota_mb": float(p[7]),
                "failed_attempts": 0, "locked_until": None, "totp_secret": None,
                "totp_enabled": False, "last_lazy_maintenance_at": None,
            })
            self.rowcount = 1
        elif s.startswith("SELECT id, password_hash, require_password, failed_attempts, locked_until, totp_enabled, totp_secret FROM users WHERE email ="):
            self._rows = [
                (u["id"], u["password_hash"], u["require_password"], u["failed_attempts"], u["locked_until"], u["totp_enabled"], u["totp_secret"])
                for u in self.db["users"] if u["email"] == p[0]
            ]
        elif s.startswith("UPDATE users SET failed_attempts = 0"):
            for u in self.db["users"]:
                if u["id"] == p[0]:
                    u["failed_attempts"], u["locked_until"] = 0, None
        elif s.startswith("UPDATE users SET failed_attempts = %s"):
            for u in self.db["users"]:
                if u["id"] == p[2]:
                    u["failed_attempts"], u["locked_until"] = p[0], p[1]
        elif s.startswith("SELECT name, course, settings, require_password FROM users WHERE id ="):
            self._rows = [(u["name"], u["course"], u["settings"], u["require_password"]) for u in self.db["users"] if u["id"] == p[0]]
        elif s.startswith("UPDATE users SET name ="):
            for u in self.db["users"]:
                if u["id"] == p[2]:
                    u["name"], u["course"] = p[0], p[1]
        elif s.startswith("SELECT settings FROM users WHERE id ="):
            self._rows = [(u["settings"],) for u in self.db["users"] if u["id"] == p[0]]
        elif s.startswith("UPDATE users SET settings ="):
            for u in self.db["users"]:
                if u["id"] == p[1]:
                    u["settings"] = json.loads(p[0])
        elif s.startswith("SELECT password_hash FROM users WHERE id ="):
            self._rows = [(u["password_hash"],) for u in self.db["users"] if u["id"] == p[0]]
        elif s.startswith("UPDATE users SET password_hash = %s, require_password = TRUE, settings ="):
            for u in self.db["users"]:
                if u["id"] == p[2]:
                    u["password_hash"], u["require_password"], u["settings"] = p[0], True, json.loads(p[1])
        elif s.startswith("UPDATE users SET require_password = FALSE, settings ="):
            for u in self.db["users"]:
                if u["id"] == p[1]:
                    u["require_password"], u["settings"] = False, json.loads(p[0])
        elif s.startswith("UPDATE users SET password_hash ="):
            for u in self.db["users"]:
                if u["id"] == p[1]:
                    u["password_hash"], u["require_password"] = p[0], True
        elif s.startswith("SELECT quota_mb FROM users WHERE id ="):
            self._rows = [(u["quota_mb"],) for u in self.db["users"] if u["id"] == p[0]]
        elif s.startswith("SELECT last_lazy_maintenance_at FROM users WHERE id ="):
            self._rows = [(u["last_lazy_maintenance_at"],) for u in self.db["users"] if u["id"] == p[0]]
        elif s.startswith("UPDATE users SET last_lazy_maintenance_at ="):
            for u in self.db["users"]:
                if u["id"] == p[1]:
                    u["last_lazy_maintenance_at"] = p[0]
        elif s.startswith("DELETE FROM users WHERE id ="):
            uid = p[0]
            for tbl in ("users", "sessions", "assignments", "documents", "document_chunks", "chat_messages", "notifications", "ai_events", "ai_cache"):
                key = "id" if tbl == "users" else "user_id"
                self.db[tbl] = [r for r in self.db[tbl] if r.get(key) != uid]

        # --- sessions ---
        elif s.startswith("INSERT INTO sessions"):
            self.db["sessions"].append({
                "token_hash": p[0], "user_id": p[1], "created_at": p[2], "last_seen_at": p[3], "expires_at": p[4],
            })
        elif s.startswith("SELECT s.user_id, s.last_seen_at, s.expires_at, u.settings FROM sessions s"):
            for sess in self.db["sessions"]:
                if sess["token_hash"] == p[0]:
                    u = next((x for x in self.db["users"] if x["id"] == sess["user_id"]), None)
                    if u:
                        self._rows = [(sess["user_id"], sess["last_seen_at"], sess["expires_at"], u["settings"])]
                        break
        elif s.startswith("UPDATE sessions SET last_seen_at ="):
            for sess in self.db["sessions"]:
                if sess["token_hash"] == p[1]:
                    sess["last_seen_at"] = p[0]
        elif s.startswith("DELETE FROM sessions WHERE token_hash ="):
            self.db["sessions"] = [x for x in self.db["sessions"] if x["token_hash"] != p[0]]

        # --- assignments ---
        elif s.startswith("INSERT INTO assignments"):
            self.db["assignments"].append({
                "id": p[0], "user_id": p[1], "name": p[2], "step": 0, "brief_name": p[3],
                "rubric_name": None, "rubric_mode": "sep", "final_name": None,
                "summary": None, "criteria": None, "plan": None, "review": None,
                "due": "", "hours": "", "size": "Medium", "bars": None,
                "checks": [False, False, False], "updated_at": datetime.now(timezone.utc),
            })
        elif s.startswith("SELECT id, name, step, brief_name") and "WHERE user_id = %s ORDER BY" in s:
            rows = [a for a in self.db["assignments"] if a["user_id"] == p[0]]
            rows.sort(key=lambda r: r["updated_at"], reverse=True)
            self._rows = [self._assign_tuple(a) for a in rows]
        elif s.startswith("SELECT id, name, step, brief_name") and "WHERE id = %s AND user_id = %s" in s:
            self._rows = [self._assign_tuple(a) for a in self.db["assignments"] if a["id"] == p[0] and a["user_id"] == p[1]]
        elif s.startswith("UPDATE assignments SET"):
            aid, uid = p[-2], p[-1]
            target = next((a for a in self.db["assignments"] if a["id"] == aid and a["user_id"] == uid), None)
            if target:
                set_part = s.split("UPDATE assignments SET", 1)[1].split("WHERE id =")[0]
                clauses = [c.strip() for c in set_part.split(",")]
                pi = 0
                for cl in clauses:
                    col = cl.split("=")[0].strip()
                    if col == "updated_at":
                        target["updated_at"] = datetime.now(timezone.utc)
                        continue
                    val = p[pi]
                    pi += 1
                    if "::jsonb" in cl and val is not None:
                        val = json.loads(val)
                    target[col] = val
                self._rows = [(aid,)]
        elif s.startswith("DELETE FROM assignments WHERE id ="):
            aid, uid = p[0], p[1]
            self.db["assignments"] = [a for a in self.db["assignments"] if not (a["id"] == aid and a["user_id"] == uid)]
            self.db["documents"] = [d for d in self.db["documents"] if not (d["assignment_id"] == aid and d["user_id"] == uid)]
            self.db["document_chunks"] = [c for c in self.db["document_chunks"] if not (c["assignment_id"] == aid and c["user_id"] == uid)]
            self.db["chat_messages"] = [m for m in self.db["chat_messages"] if not (m["assignment_id"] == aid and m["user_id"] == uid)]

        # --- documents ---
        elif s.startswith("SELECT id, filename FROM documents"):
            self._rows = [
                (d["id"], d["filename"]) for d in self.db["documents"]
                if d["user_id"] == p[0] and d["assignment_id"] == p[1] and d["kind"] == p[2] and d["sha256"] == p[3]
            ]
        elif s.startswith("UPDATE documents SET is_active = FALSE"):
            for d in self.db["documents"]:
                if d["user_id"] == p[0] and d["assignment_id"] == p[1] and d["kind"] == p[2]:
                    d["is_active"] = False
        elif s.startswith("SELECT COALESCE(MAX(version), 0) + 1 FROM documents"):
            vers = [d["version"] for d in self.db["documents"] if d["user_id"] == p[0] and d["assignment_id"] == p[1] and d["kind"] == p[2]]
            self._rows = [(max(vers, default=0) + 1,)]
        elif s.startswith("INSERT INTO documents"):
            self.db["documents"].append({
                "id": p[0], "user_id": p[1], "assignment_id": p[2], "kind": p[3],
                "filename": p[4], "mime_type": p[5], "size_bytes": p[6], "sha256": p[7],
                "extracted_text": p[8], "page_count": p[9], "blob_compressed": p[10],
                "version": p[11], "is_active": True, "created_at": datetime.now(timezone.utc),
            })
        elif s.startswith("SELECT extracted_text FROM documents"):
            rows = [
                d for d in self.db["documents"]
                if d["user_id"] == p[0] and d["assignment_id"] == p[1] and d["kind"] == p[2] and d["is_active"]
            ]
            self._rows = [(rows[-1]["extracted_text"],)] if rows else []
        elif s.startswith("SELECT id, kind, filename, size_bytes, created_at FROM documents"):
            self._rows = [
                (d["id"], d["kind"], d["filename"], d["size_bytes"], d["created_at"])
                for d in self.db["documents"] if d["user_id"] == p[0] and d["assignment_id"] == p[1]
            ]
        elif s.startswith("SELECT filename, blob_compressed, extracted_text FROM documents"):
            self._rows = [
                (d["filename"], d["blob_compressed"], d["extracted_text"])
                for d in self.db["documents"] if d["id"] == p[0] and d["user_id"] == p[1]
            ]
        elif s.startswith("SELECT assignment_id, kind, is_active FROM documents"):
            self._rows = [(d["assignment_id"], d["kind"], d["is_active"]) for d in self.db["documents"] if d["id"] == p[0] and d["user_id"] == p[1]]
        elif s.startswith("DELETE FROM documents WHERE id ="):
            self.db["documents"] = [d for d in self.db["documents"] if not (d["id"] == p[0] and d["user_id"] == p[1])]
            self.db["document_chunks"] = [c for c in self.db["document_chunks"] if c["document_id"] != p[0]]
        elif s.startswith("DELETE FROM documents WHERE user_id = %s AND kind = 'final' AND is_active = FALSE"):
            rem = [d["id"] for d in self.db["documents"] if d["user_id"] == p[0] and d["kind"] == "final" and not d["is_active"]]
            self.db["documents"] = [d for d in self.db["documents"] if d["id"] not in set(rem)]
            self._rows = [(rid,) for rid in rem]
        elif s.startswith("DELETE FROM documents WHERE user_id = %s AND kind = 'final' AND created_at <="):
            before = len(self.db["documents"])
            self.db["documents"] = [d for d in self.db["documents"] if not (d["user_id"] == p[0] and d["kind"] == "final" and d["created_at"] <= p[1])]
            self.rowcount = before - len(self.db["documents"])
        elif s.startswith("SELECT assignment_id, kind, filename, blob_compressed, extracted_text FROM documents"):
            self._rows = [
                (d["assignment_id"], d["kind"], d["filename"], d["blob_compressed"], d["extracted_text"])
                for d in self.db["documents"] if d["user_id"] == p[0]
            ]
        elif s.startswith("SELECT kind, COALESCE(SUM("):
            by_k: dict[str, int] = {}
            for d in self.db["documents"]:
                if d["user_id"] == p[0]:
                    sz = len(d["blob_compressed"] or b"") + len((d["extracted_text"] or "").encode("utf-8"))
                    by_k[d["kind"]] = by_k.get(d["kind"], 0) + sz
            self._rows = list(by_k.items())

        # --- document_chunks ---
        elif s.startswith("DELETE FROM document_chunks WHERE user_id ="):
            self.db["document_chunks"] = [c for c in self.db["document_chunks"] if not (c["user_id"] == p[0] and c["document_id"] == p[1])]
        elif s.startswith("INSERT INTO document_chunks"):
            cid = len(self.db["document_chunks"]) + 1
            vec = [float(x) for x in p[8].strip("[]").split(",")]
            self.db["document_chunks"].append({
                "id": cid, "user_id": p[0], "assignment_id": p[1], "document_id": p[2],
                "ord": p[3], "page": p[4], "section": p[5], "doc_kind": p[6], "text": p[7], "embedding": vec,
            })
        elif s.startswith("SELECT doc_kind, COALESCE(SUM("):
            by_k = {}
            for c in self.db["document_chunks"]:
                if c["user_id"] == p[1]:
                    by_k[c["doc_kind"]] = by_k.get(c["doc_kind"], 0) + len(c["text"].encode()) + int(p[0])
            self._rows = list(by_k.items())
        elif "FROM document_chunks" in s and "embedding <=>" in s:
            q_vec = [float(x) for x in p[0].strip("[]").split(",")]
            uid, aid = p[1], p[2]
            hits = []
            for c in self.db["document_chunks"]:
                if c["user_id"] == uid and c["assignment_id"] == aid:
                    sim = sum(a * b for a, b in zip(q_vec, c["embedding"]))
                    hits.append((c["id"], c["doc_kind"], c["page"], c["section"], c["text"], sim))
            hits.sort(key=lambda x: x[5], reverse=True)
            self._rows = hits[:p[-1]]
        elif "FROM document_chunks" in s and "websearch_to_tsquery" in s:
            q_terms = {w.lower().strip("?.,") for w in p[0].split() if len(w) > 2}
            uid, aid = p[1], p[2]
            hits = []
            for c in self.db["document_chunks"]:
                if c["user_id"] == uid and c["assignment_id"] == aid:
                    cnt = sum(1 for t in q_terms if t in c["text"].lower())
                    if cnt > 0:
                        hits.append((c["id"], c["doc_kind"], c["page"], c["section"], c["text"], float(cnt)))
            hits.sort(key=lambda x: x[5], reverse=True)
            self._rows = hits[:p[-1]]

        # --- chat_messages ---
        elif s.startswith("INSERT INTO chat_messages"):
            self.db["chat_messages"].append({
                "id": p[0], "assignment_id": p[1], "user_id": p[2], "role": p[3],
                "text": p[4], "source": p[5], "audio_compressed": p[6], "audio_bytes_len": p[7],
                "created_at": p[8], "expires_at": p[9],
            })
        elif s.startswith("SELECT role, text, source, audio_compressed FROM chat_messages"):
            self._rows = [
                (m["role"], m["text"], m["source"], m["audio_compressed"])
                for m in self.db["chat_messages"] if m["user_id"] == p[0] and m["assignment_id"] == p[1]
            ]
        elif s.startswith("SELECT COALESCE(SUM(octet_length(text)), 0)"):
            txt_b = sum(len(m["text"].encode()) for m in self.db["chat_messages"] if m["user_id"] == p[0])
            aud_b = sum(len(m["audio_compressed"] or b"") for m in self.db["chat_messages"] if m["user_id"] == p[0])
            self._rows = [(txt_b, aud_b)]
        elif s.startswith("SELECT m.assignment_id, a.name, m.id, m.role, m.text, m.created_at, m.expires_at FROM chat_messages m"):
            uid = p[0]
            q_str = p[2] if ("AND m.assignment_id =" in s and "tsv @@" in s) else (p[1] if "tsv @@" in s else "")
            aid_f = p[1] if "AND m.assignment_id =" in s else None
            rows = []
            for m in self.db["chat_messages"]:
                if m["user_id"] != uid:
                    continue
                if aid_f and m["assignment_id"] != aid_f:
                    continue
                if q_str and q_str.lower() not in m["text"].lower():
                    continue
                a = next((x for x in self.db["assignments"] if x["id"] == m["assignment_id"]), None)
                rows.append((m["assignment_id"], a["name"] if a else "", m["id"], m["role"], m["text"], m["created_at"], m["expires_at"]))
            rows.sort(key=lambda r: r[5], reverse=True)
            self._rows = rows[:p[-1]]
        elif s.startswith("DELETE FROM chat_messages WHERE user_id = %s AND expires_at <="):
            before = len(self.db["chat_messages"])
            self.db["chat_messages"] = [m for m in self.db["chat_messages"] if not (m["user_id"] == p[0] and m["expires_at"] <= p[1])]
            self.rowcount = before - len(self.db["chat_messages"])
        elif s.startswith("SELECT COUNT(*) FROM chat_messages WHERE user_id = %s AND expires_at >"):
            cnt = sum(1 for m in self.db["chat_messages"] if m["user_id"] == p[0] and p[1] < m["expires_at"] <= p[2])
            self._rows = [(cnt,)]
        elif s.startswith("SELECT COUNT(*) FILTER"):
            now_v, warn_v, uid = p[0], p[1], p[2]
            ms = [m for m in self.db["chat_messages"] if m["user_id"] == uid]
            exp = sum(1 for m in ms if now_v < m["expires_at"] <= warn_v)
            oldest = min((m["expires_at"] for m in ms), default=None)
            self._rows = [(exp, oldest)]

        # --- notifications ---
        elif s.startswith("INSERT INTO notifications"):
            uid, dkey = p[1], p[2]
            if len(p) == 5:
                kind, ic, title, sub = "retention", "🗑️", p[3], p[4]
            else:
                kind, ic, title, sub = p[3], p[4], p[5], p[6]
            if not any(n["user_id"] == uid and n["dedupe_key"] == dkey for n in self.db["notifications"]):
                self.db["notifications"].append({
                    "id": p[0], "user_id": uid, "dedupe_key": dkey, "kind": kind,
                    "ic": ic, "title": title, "sub": sub, "created_at": datetime.now(timezone.utc), "read_at": None,
                })
                self.rowcount = 1
        elif s.startswith("SELECT id, ic, title, sub, created_at, read_at FROM notifications"):
            rows = [n for n in self.db["notifications"] if n["user_id"] == p[0]]
            rows.sort(key=lambda r: r["created_at"], reverse=True)
            self._rows = [(n["id"], n["ic"], n["title"], n["sub"], n["created_at"], n["read_at"]) for n in rows[:p[1]]]
        elif s.startswith("UPDATE notifications SET read_at = now()"):
            for n in self.db["notifications"]:
                if n["user_id"] == p[0]:
                    if len(p) == 1 or n["id"] in p[1]:
                        n["read_at"] = datetime.now(timezone.utc)
        elif s.startswith("DELETE FROM notifications WHERE user_id = %s AND read_at IS NOT NULL"):
            before = len(self.db["notifications"])
            self.db["notifications"] = [n for n in self.db["notifications"] if not (n["user_id"] == p[0] and n["read_at"] and n["read_at"] <= p[1])]
            self.rowcount = before - len(self.db["notifications"])

        # --- ai_cache & ai_events & announcements ---
        elif s.startswith("SELECT payload FROM ai_cache"):
            self._rows = [(c["payload"],) for c in self.db["ai_cache"] if c["user_id"] == p[0] and c["cache_key"] == p[1]]
        elif s.startswith("INSERT INTO ai_cache"):
            if not any(c["user_id"] == p[0] and c["cache_key"] == p[1] for c in self.db["ai_cache"]):
                self.db["ai_cache"].append({"user_id": p[0], "cache_key": p[1], "feature": p[2], "payload": json.loads(p[3])})
        elif s.startswith("SELECT COUNT(*) FROM ai_events"):
            self._rows = [(sum(1 for e in self.db["ai_events"] if e["user_id"] == p[0]),)]
        elif s.startswith("INSERT INTO ai_events"):
            self.db["ai_events"].append({"user_id": p[0], "feature": p[1], "model": p[2], "tokens_in": p[3], "tokens_out": p[4], "latency_ms": p[5], "status": p[6]})
        elif s.startswith("SELECT id, title, body FROM announcements"):
            self._rows = [(a["id"], a["title"], a["body"]) for a in self.db["announcements"] if a["active"]]

    @staticmethod
    def _assign_tuple(a: dict) -> tuple:
        return (
            a["id"], a["name"], a["step"], a["brief_name"], a["rubric_name"], a["rubric_mode"], a["final_name"],
            a["summary"], a["criteria"], a["plan"], a["review"], a["due"], a["hours"], a["size"], a["bars"], a["checks"],
        )

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakeConn:
    def __init__(self, db: dict[str, list[dict]]):
        self.db = db

    def cursor(self):
        return FakeCursor(self.db)

    def commit(self):
        pass

    def rollback(self):
        pass


class FakePool:
    def __init__(self):
        self.db: dict[str, list[dict]] = {
            "users": [], "sessions": [], "assignments": [], "documents": [],
            "document_chunks": [], "chat_messages": [], "notifications": [],
            "ai_events": [], "ai_cache": [], "announcements": [],
        }

    @contextmanager
    def connection(self):
        yield FakeConn(self.db)

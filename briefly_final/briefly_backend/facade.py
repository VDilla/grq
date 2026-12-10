"""RealBackend: the single facade class imported by the Streamlit frontend."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, fields
from typing import Any, Callable, Optional

from briefly_ai.config import AIConfig
from briefly_ai.exceptions import BrieflyAIError
from briefly_ai.features.ask import NO_ANSWER, AskEngine
from briefly_ai.features.brief import BriefAnalyzer
from briefly_ai.features.planner import Planner
from briefly_ai.features.review import ReviewEngine
from briefly_ai.features.rubric import RubricAnalyzer
from briefly_ai.ingest.processor import DocumentProcessor
from briefly_ai.integrity.guard import IntegrityGuard
from briefly_ai.llm.client import HybridLLMClient, LLMClient
from briefly_ai.nlp.extractors import extract_word_count
from briefly_ai.rag.embedder import Embedder
from briefly_ai.rag.retriever import HybridRetriever
from briefly_ai.rag.vector_store import PgVectorStore
from briefly_ai.schemas import LLMUsage
from briefly_ai.speech.transcriber import Transcriber
from briefly_backend.ai_quota import AIQuotaService
from briefly_backend.assignments import AssignmentService
from briefly_backend.auth import AuthService
from briefly_backend.config import BackendConfig
from briefly_backend.db import transaction
from briefly_backend.documents import DocumentService
from briefly_backend.errors import BackendError, SessionExpired
from briefly_backend.export import ExportService
from briefly_backend.history import HistoryService
from briefly_backend.notifications import NotificationService
from briefly_backend.retention import RetentionService
from briefly_backend.storage import StorageService

logger = logging.getLogger("briefly_backend.facade")


@dataclass
class AssignmentRecord:
    """Matches the frozen Assignment dataclass field-for-field."""
    id: str
    name: str
    step: int = 0
    brief_name: Optional[str] = None
    rubric_name: Optional[str] = None
    rubric_mode: str = "sep"
    final_name: Optional[str] = None
    summary: Optional[dict] = None
    criteria: Optional[list] = None
    plan: Optional[dict] = None
    review: Optional[dict] = None
    due: str = ""
    hours: str = ""
    size: str = "Medium"
    bars: Optional[list] = None
    checks: list = field(default_factory=lambda: [False, False, False])
    chat: list = field(default_factory=list)


def _default_bars(stages: list[dict]) -> list[list[int]]:
    out, c = [], 0.0
    for s in stages:
        out.append([round(c * 100), round(s["share"] * 100)])
        c += s["share"]
    return out


class RealBackend:
    """Per-session backend facade. Never cache an instance of this class across users."""

    requires_login = True

    def __init__(
        self,
        *,
        pool: Any,
        llm: Optional[LLMClient] = None,
        config: Optional[BackendConfig] = None,
        assignment_cls: Optional[Callable[..., Any]] = None,
    ):
        self.pool = pool
        self.config = config or BackendConfig.load(require_ai=(llm is None))
        self._assignment_cls = assignment_cls or AssignmentRecord
        self._session_token: Optional[str] = None
        self._active_user_id: Optional[str] = None

        ai_cfg = AIConfig(
            main_model=self.config.main_model,
            lite_model=self.config.lite_model,
            embedding_model=self.config.embedding_model,
            speech_model=self.config.speech_model,
            ocr_model=self.config.ocr_model,
            groq_api_key=self.config.groq_api_key,
            groq_model=self.config.groq_model,
            groq_speech_model=self.config.groq_speech_model,
            ask_mode=self.config.ask_mode,
        )
        self.ai_quota = AIQuotaService(pool, daily_limit=self.config.ai_calls_per_user_per_day)

        def _usage_hook(u: LLMUsage) -> None:
            if self._active_user_id:
                self.ai_quota.log_usage(self._active_user_id, u)

        self.llm: LLMClient = llm or HybridLLMClient(
            groq_api_key=self.config.groq_api_key,
            gemini_api_key=self.config.gemini_api_key,
            config=ai_cfg,
            usage_hook=_usage_hook,
        )

        self.auth = AuthService(pool, default_quota_mb=self.config.default_quota_mb)
        self.storage = StorageService(pool)
        self.assignments = AssignmentService(pool)
        self.vector_store = PgVectorStore(pool)
        self.embedder = Embedder(self.llm)
        self.processor = DocumentProcessor(config=ai_cfg, llm=self.llm)
        self.documents = DocumentService(
            pool=pool,
            processor=self.processor,
            embedder=self.embedder,
            vector_store=self.vector_store,
            storage=self.storage,
            assignments=self.assignments,
        )
        self.history = HistoryService(pool, retention_days=self.config.retention_chat_days)
        self.notifications = NotificationService(pool)
        self.retention = RetentionService(
            pool,
            chat_days=self.config.retention_chat_days,
            final_days=self.config.retention_final_days,
        )
        self.exporter = ExportService(pool, self.assignments, self.storage)

        self.brief_ai = BriefAnalyzer(llm=self.llm, config=ai_cfg)
        self.rubric_ai = RubricAnalyzer(llm=self.llm, config=ai_cfg)
        self.planner_ai = Planner(llm=self.llm, config=ai_cfg)
        self.retriever = HybridRetriever(store=self.vector_store, llm=self.llm, config=ai_cfg)
        self.guard = IntegrityGuard(llm=self.llm, config=ai_cfg)
        self.ask_ai = AskEngine(llm=self.llm, retriever=self.retriever, config=ai_cfg, guard=self.guard)
        self.review_ai = ReviewEngine(llm=self.llm, config=ai_cfg)
        self.transcriber = Transcriber(llm=self.llm, config=ai_cfg)

    def _uid(self) -> str:
        uid = self.auth.validate_session(self._session_token)
        self._active_user_id = uid
        return uid

    def _to_assignment(self, d: dict) -> Any:
        known = {f.name for f in fields(self._assignment_cls)}
        return self._assignment_cls(**{k: v for k, v in d.items() if k in known})

    def _maybe_lazy_maintenance(self, uid: str) -> None:
        try:
            ran = self.retention.run_lazy_maintenance_if_due(uid)
            if ran:
                prof = self.auth.get_profile(uid)
                assigns = self.assignments.list_assignments(uid)
                used, quota = self.storage.storage_usage(uid)
                self.notifications.generate_for_user(
                    uid,
                    settings=prof["settings"],
                    assignments=assigns,
                    used_mb=used,
                    quota_mb=quota,
                )
        except Exception as exc:
            logger.warning("lazy_maintenance skipped user=%s err=%s", uid, type(exc).__name__)

    def _cache_get(self, uid: str, key: str) -> Optional[Any]:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT payload FROM ai_cache WHERE user_id = %s AND cache_key = %s",
                    (uid, key),
                )
                row = cur.fetchone()
                return row[0] if row else None

    def _cache_put(self, uid: str, key: str, feature: str, payload: Any) -> None:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO ai_cache (user_id, cache_key, feature, payload)
                    VALUES (%s, %s, %s, %s::jsonb)
                    ON CONFLICT (user_id, cache_key) DO NOTHING
                    """,
                    (uid, key, feature, json.dumps(payload)),
                )

    # ---------------------------------------------------------------- auth & profile
    def sign_up(self, email: str, password: str = "", name: str = "", course: str = "") -> bool:
        uid, token = self.auth.sign_up(email, password, name, course)
        self._session_token = token
        self._active_user_id = uid
        self._maybe_lazy_maintenance(uid)
        return True

    def sign_in(self, email: str = "", password: str = "", totp_code: Optional[str] = None) -> bool:
        uid, token = self.auth.sign_in(email, password, totp_code=totp_code)
        self._session_token = token
        self._active_user_id = uid
        self._maybe_lazy_maintenance(uid)
        return True

    def sign_out(self) -> None:
        self.auth.sign_out(self._session_token)
        self._session_token = None
        self._active_user_id = None

    def get_profile(self) -> dict:
        uid = self._uid()
        self._maybe_lazy_maintenance(uid)
        return self.auth.get_profile(uid)

    def save_profile(self, name: str, course: str) -> dict:
        return self.auth.save_profile(self._uid(), name, course)

    def save_settings(self, settings: dict) -> dict:
        return self.auth.save_settings(self._uid(), settings)

    def set_password_enabled(self, enabled: bool, new_password: str = "") -> dict:
        return self.auth.set_password_enabled(self._uid(), enabled, new_password)

    def change_password(self, old: str, new: str) -> None:
        self.auth.change_password(self._uid(), old, new)

    def delete_account(self) -> None:
        uid = self._uid()
        self.auth.delete_account(uid)
        self._session_token = None
        self._active_user_id = None

    def setup_totp(self) -> dict:
        return self.auth.setup_totp(self._uid())

    def verify_totp(self, code: str) -> bool:
        return self.auth.verify_totp(self._uid(), code)

    def disable_totp(self, password: str) -> None:
        self.auth.disable_totp(self._uid(), password)

    # ---------------------------------------------------------------- assignments & docs
    def list_assignments(self) -> list[Any]:
        uid = self._uid()
        return [self._to_assignment(d) for d in self.assignments.list_assignments(uid)]

    def create_assignment(self, name: str, brief: Optional[tuple[str, bytes]] = None) -> Any:
        uid = self._uid()
        a = self.assignments.create_assignment(uid, name)
        if brief:
            fname, raw = brief
            return self.upload_document(a["id"], "brief", filename=fname, data=raw)
        return self._to_assignment(a)

    def rename_assignment(self, aid: str, name: str) -> Any:
        return self._to_assignment(self.assignments.rename_assignment(self._uid(), aid, name))

    def delete_assignment(self, aid: str) -> None:
        self.assignments.delete_assignment(self._uid(), aid)

    def update_assignment(self, aid: str, **fields_: Any) -> Any:
        return self._to_assignment(self.assignments.update_assignment(self._uid(), aid, **fields_))

    def upload_document(
        self,
        aid: str,
        kind: str,
        filename: Optional[str] = None,
        data: Optional[bytes] = None,
        text: Optional[str] = None,
    ) -> Any:
        uid = self._uid()
        try:
            updated = self.documents.upload_document(uid, aid, kind, filename=filename, data=data, text=text)
            return self._to_assignment(updated)
        except BrieflyAIError as exc:
            raise BackendError(str(exc)) from exc

    def list_documents(self, aid: str) -> list[dict]:
        return self.documents.list_documents(self._uid(), aid)

    def download_document(self, doc_id: str) -> tuple[str, bytes]:
        return self.documents.download_document(self._uid(), doc_id)

    def delete_document(self, doc_id: str) -> Any:
        return self._to_assignment(self.documents.delete_document(self._uid(), doc_id))

    # ---------------------------------------------------------------- AI features
    def explain_brief(self, aid: str) -> Any:
        uid = self._uid()
        a = self.assignments.get_assignment(uid, aid)
        brief_text = self.documents.get_active_text(uid, aid, "brief")
        if not a.get("brief_name") or not brief_text:
            raise BackendError("Add your assignment first.")
        ck = self.brief_ai.cache_key(brief_text)
        cached = self._cache_get(uid, ck)
        if cached:
            return self._to_assignment(self.assignments.update_assignment(uid, aid, summary=cached))

        self.ai_quota.check_and_enforce(uid)
        try:
            res = self.brief_ai.analyze(brief_text, assignment_name=a["name"])
            payload = {
                "job": res.job,
                "type": res.type,
                "words": res.words,
                "due": res.due,
                "steps": res.steps,
                "watch": res.watch,
                "requirements": res.requirements,
            }
            self._cache_put(uid, ck, "explain_brief", payload)
            updates: dict[str, Any] = {"summary": payload}
            if not a.get("due") and res.due_iso:
                updates["due"] = res.due_iso
            return self._to_assignment(self.assignments.update_assignment(uid, aid, **updates))
        except BrieflyAIError as exc:
            raise BackendError(str(exc)) from exc

    def extract_criteria(self, aid: str) -> Any:
        uid = self._uid()
        a = self.assignments.get_assignment(uid, aid)
        kind = "brief" if a.get("rubric_mode") == "inc" else "rubric"
        src_text = self.documents.get_active_text(uid, aid, kind)
        if not src_text:
            raise BackendError("Add your marking guide first.")
        ck = self.rubric_ai.cache_key(src_text)
        cached = self._cache_get(uid, ck)
        if cached:
            return self._to_assignment(self.assignments.update_assignment(uid, aid, criteria=cached))

        self.ai_quota.check_and_enforce(uid)
        try:
            items = self.rubric_ai.analyze(src_text)
            payload = [
                {
                    "name": c.name,
                    "weight": c.weight,
                    "top": c.top,
                    "lose": c.lose,
                    "weight_inferred": c.weight_inferred,
                }
                for c in items
            ]
            self._cache_put(uid, ck, "extract_criteria", payload)
            return self._to_assignment(self.assignments.update_assignment(uid, aid, criteria=payload))
        except BrieflyAIError as exc:
            raise BackendError(str(exc)) from exc

    def make_plan(self, aid: str) -> Any:
        uid = self._uid()
        a = self.assignments.get_assignment(uid, aid)
        self.ai_quota.check_and_enforce(uid)
        brief_text = self.documents.get_active_text(uid, aid, "brief")
        _, word_target = extract_word_count(brief_text)
        summary = a.get("summary") or {}
        criteria = a.get("criteria") or []
        try:
            p = self.planner_ai.build_plan(
                assignment_name=a["name"],
                size=a.get("size", "Medium"),
                due_iso=a.get("due", ""),
                hours_per_week=a.get("hours", ""),
                word_target=word_target,
                assignment_type=summary.get("type", "report"),
                summary_job=summary.get("job", ""),
                criteria_names=[c["name"] for c in criteria if c.get("name")],
            )
            stages_dict = [
                {"name": s.name, "share": s.share, "do": s.do, "done": s.done, "crit": s.crit}
                for s in p.stages
            ]
            plan_payload = {
                "total_hours": p.total_hours,
                "job": p.job,
                "stages": stages_dict,
                "sections": p.sections,
                "start_date": p.start_date,
                "infeasible_warning": p.infeasible_warning,
            }
            bars = _default_bars(stages_dict)
            return self._to_assignment(self.assignments.update_assignment(uid, aid, plan=plan_payload, bars=bars))
        except BrieflyAIError as exc:
            raise BackendError(str(exc)) from exc

    def ask(self, aid: str, question: str) -> Any:
        uid = self._uid()
        a = self.assignments.get_assignment(uid, aid)
        q = (question or "").strip()
        if not q:
            raise BackendError("Please enter a question.")
        self.ai_quota.check_and_enforce(uid)
        self.history.append_message(uid, aid, role="me", text=q)
        try:
            ans = self.ask_ai.answer(
                user_id=uid,
                assignment_id=aid,
                question=q,
                chat_history=a.get("chat", []),
            )
            self.history.append_message(uid, aid, role=ans.role, text=ans.text, source=ans.source)
        except BrieflyAIError:
            self.history.append_message(uid, aid, role="no", text=NO_ANSWER, source=None)
        return self._to_assignment(self.assignments.get_assignment(uid, aid))

    def transcribe(self, audio: bytes) -> str:
        uid = self._uid()
        if not audio:
            return ""
        self.ai_quota.check_and_enforce(uid)
        try:
            return self.transcriber.transcribe(audio)
        except BrieflyAIError as exc:
            raise BackendError(str(exc)) from exc

    def ask_voice(self, aid: str, audio: bytes) -> Any:
        uid = self._uid()
        a = self.assignments.get_assignment(uid, aid)
        self.storage.enforce_quota(uid, len(audio or b""))
        try:
            text = self.transcribe(audio)
        except BackendError:
            text = ""

        if text.strip():
            self.ai_quota.check_and_enforce(uid)
            self.history.append_message(uid, aid, role="me", text=text.strip(), audio_bytes=audio)
            ans = self.ask_ai.answer(
                user_id=uid,
                assignment_id=aid,
                question=text.strip(),
                chat_history=a.get("chat", []),
            )
            self.history.append_message(uid, aid, role=ans.role, text=ans.text, source=ans.source)
        else:
            self.history.append_message(uid, aid, role="me", text="🎤 Voice message", audio_bytes=audio)
            self.history.append_message(
                uid,
                aid,
                role="no",
                text="I could not hear a clear question in that recording. Please try again or type your question.",
                source=None,
            )
        return self._to_assignment(self.assignments.get_assignment(uid, aid))

    def review_final(self, aid: str) -> Any:
        uid = self._uid()
        a = self.assignments.get_assignment(uid, aid)
        draft_text = self.documents.get_active_text(uid, aid, "final")
        if not a.get("final_name") or not draft_text:
            raise BackendError("Add your finished assignment first.")
        brief_text = self.documents.get_active_text(uid, aid, "brief")
        criteria = a.get("criteria") or [
            {"name": "Analysis and understanding", "weight": 40},
            {"name": "Evidence and referencing", "weight": 30},
            {"name": "Structure and clarity", "weight": 30},
        ]
        summary = a.get("summary") or {}
        _, word_limit = extract_word_count(brief_text)
        self.ai_quota.check_and_enforce(uid)
        try:
            rv = self.review_ai.review(
                draft_text=draft_text,
                brief_text=brief_text,
                criteria=criteria,
                requirements=summary.get("requirements"),
                word_limit=word_limit,
            )
            payload = {
                "score": rv.score,
                "criteria": [
                    {"name": c.name, "weight": c.weight, "status": c.status, "note": c.note}
                    for c in rv.criteria
                ],
                "requirements": [{"text": r.text, "status": r.status} for r in rv.requirements],
            }
            updated = self.assignments.update_assignment(uid, aid, review=payload)
            prof = self.auth.get_profile(uid)
            used, quota = self.storage.storage_usage(uid)
            self.notifications.generate_for_user(
                uid,
                settings=prof["settings"],
                assignments=[updated],
                used_mb=used,
                quota_mb=quota,
            )
            return self._to_assignment(updated)
        except BrieflyAIError as exc:
            raise BackendError(str(exc)) from exc

    # ---------------------------------------------------------------- storage, history, notifs, retention, export
    def storage_usage(self) -> tuple[float, float]:
        return self.storage.storage_usage(self._uid())

    def storage_breakdown(self) -> dict[str, float]:
        return self.storage.storage_breakdown(self._uid())

    def clear_old_drafts(self) -> int:
        return self.storage.clear_old_drafts(self._uid())

    def export_all(self) -> bytes:
        return self.exporter.export_user_zip(self._uid())

    def list_notifications(self, limit: int = 50) -> list[dict]:
        return self.notifications.list_notifications(self._uid(), limit=limit)

    def mark_notifications_read(self, ids: Optional[list[str]] = None) -> None:
        self.notifications.mark_read(self._uid(), ids=ids)

    def search_history(self, query: str = "", aid: Optional[str] = None, limit: int = 50) -> list[dict]:
        return self.history.search_history(self._uid(), query=query, aid=aid, limit=limit)

    def retention_info(self) -> dict:
        return self.retention.retention_info(self._uid())

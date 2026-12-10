"""Post-deploy smoke test: prints PASS or FAIL for each core step."""
from __future__ import annotations

import os
import sys
import uuid

from briefly_backend.config import BackendConfig
from briefly_backend.db import create_pool
from briefly_backend.facade import RealBackend
from briefly_backend.migrate import run_migrations


def _step(name: str, fn) -> bool:
    try:
        fn()
        print(f"PASS - {name}")
        return True
    except Exception as exc:
        print(f"FAIL - {name}: {exc}")
        return False


def main() -> int:
    cfg = BackendConfig.load()
    run_migrations(cfg.database_url_direct)
    pool = create_pool(cfg.database_url, min_size=1, max_size=3)
    be = RealBackend(pool=pool, config=cfg)
    email = f"smoke_{uuid.uuid4().hex[:8]}@briefly.edu"
    state: dict = {}
    ok = True

    try:
        ok &= _step("sign up", lambda: be.sign_up(email, "SmokePass123!", "Smoke Tester", "CS101") or None)

        def _upload():
            a = be.create_assignment("Smoke Test Report")
            a = be.upload_document(
                a.id,
                "brief",
                text=(
                    "Write a 1,500 word report analysing AI in healthcare. "
                    "Due 14 November 2026. "
                    "Marking criteria: Analysis (50%), Evidence (50%)."
                ),
            )
            state["aid"] = a.id

        ok &= _step("upload brief", _upload)
        ok &= _step("breakdown", lambda: _assert_attr(be.explain_brief(state["aid"]), "summary"))
        ok &= _step(
            "rubric",
            lambda: (
                be.update_assignment(state["aid"], rubric_mode="inc"),
                _assert_attr(be.extract_criteria(state["aid"]), "criteria"),
            ),
        )
        ok &= _step("plan", lambda: _assert_attr(be.make_plan(state["aid"]), "plan"))
        ok &= _step("ask", lambda: _assert_chat(be.ask(state["aid"], "What is the word limit?")))
        ok &= _step(
            "review",
            lambda: (
                be.upload_document(
                    state["aid"],
                    "final",
                    text="AI helps radiology (Smith, 2024).\n\nReferences\nSmith (2024).",
                ),
                _assert_attr(be.review_final(state["aid"]), "review"),
            ),
        )
        ok &= _step("history", lambda: _assert_nonempty(be.search_history("word")))
        ok &= _step("notifications", lambda: isinstance(be.list_notifications(), list) or _fail("not a list"))
        ok &= _step("delete", lambda: be.delete_account())
    finally:
        pool.close()

    return 0 if ok else 1


def _assert_attr(obj, attr: str) -> None:
    if not getattr(obj, attr, None):
        raise AssertionError(f"{attr} is empty")


def _assert_chat(obj) -> None:
    if not obj.chat:
        raise AssertionError("chat is empty")


def _assert_nonempty(val) -> None:
    if not val:
        raise AssertionError("expected non-empty result")


def _fail(msg: str) -> None:
    raise AssertionError(msg)


if __name__ == "__main__":
    sys.exit(main())

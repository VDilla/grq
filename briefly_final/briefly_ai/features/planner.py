"""Planner: deterministic scheduling, hours conservation, and optional LLM text personalisation."""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Optional

from briefly_ai.config import AIConfig
from briefly_ai.integrity.guard import strip_html
from briefly_ai.llm.client import LLMClient
from briefly_ai.prompts import load_prompt
from briefly_ai.schemas import AssignmentPlan, PlanStage, PlannerPersonalisationLLM

_BASE_HOURS = {"Small": 8, "Medium": 18, "Big": 32}

_STAGE_TEMPLATES = [
    ("Research", 0.25, "Gather core academic sources and note key points for each requirement.", "Source list and brief notes ready"),
    ("Plan your answer", 0.15, "Outline each section with its main point and target word count.", "Section-by-section outline complete"),
    ("Write", 0.40, "Draft each section focusing on answering the prompt with evidence.", "Full first draft written"),
    ("Check", 0.12, "Check marking criteria, citations, and word count.", "All checks ticked and citations verified"),
    ("Hand in", 0.08, "Export in the required format and submit before the deadline.", "Assignment submitted"),
]


def _estimate_total_hours(size: str, word_target: Optional[int], assignment_type: str) -> int:
    hrs = float(_BASE_HOURS.get(size, 18))
    if word_target:
        if word_target >= 3000:
            hrs *= 1.25
        elif word_target <= 1000:
            hrs *= 0.8
    if assignment_type.lower() in ("lab report", "project"):
        hrs *= 1.15
    return max(4, min(80, round(hrs)))


def _default_sections(word_target: int, assignment_type: str) -> list[list]:
    if assignment_type.lower() == "essay":
        shares = [("Introduction and thesis", 0.10), ("Body argument 1", 0.25), ("Body argument 2", 0.25), ("Counter-argument", 0.25), ("Conclusion", 0.15)]
    else:
        shares = [("Introduction", 0.10), ("Main analysis", 0.35), ("Discussion and comparison", 0.35), ("Recommendations", 0.10), ("Conclusion", 0.10)]
    out = [[name, max(50, round(word_target * sh))] for name, sh in shares]
    diff = word_target - sum(w for _, w in out)
    out[1][1] = max(50, out[1][1] + diff)
    return out


class Planner:
    def __init__(self, llm: Optional[LLMClient] = None, config: Optional[AIConfig] = None):
        self.llm = llm
        self.config = config or AIConfig.from_env()

    def build_plan(
        self,
        *,
        assignment_name: str,
        size: str = "Medium",
        due_iso: str = "",
        hours_per_week: str = "",
        word_target: Optional[int] = None,
        assignment_type: str = "report",
        summary_job: str = "",
        criteria_names: Optional[list[str]] = None,
        today: Optional[date] = None,
    ) -> AssignmentPlan:
        start = today or date.today()
        target_words = word_target or 1500
        total_hours = _estimate_total_hours(size, word_target, assignment_type)

        due_dt: Optional[date] = None
        if due_iso:
            try:
                due_dt = date.fromisoformat(due_iso)
            except ValueError:
                due_dt = None
        if due_dt is None or due_dt <= start:
            due_dt = start + timedelta(days=28)

        span_days = max(3, (due_dt - start).days)
        weeks = max(1.0, span_days / 7.0)
        needed_hpw = math.ceil(total_hours / weeks)
        avail_hpw = int(hours_per_week) if str(hours_per_week).strip().isdigit() else 0
        warning = None
        if avail_hpw > 0 and needed_hpw > avail_hpw:
            warning = f"You need about {needed_hpw} hours a week to finish on time, but set {avail_hpw} hours a week."

        crits = criteria_names or ["Analysis", "Structure", "Referencing"]
        default_stages = [
            PlanStage(
                name=name,
                share=share,
                do=do_txt,
                done=done_txt,
                crit=crits[idx % len(crits)],
            )
            for idx, (name, share, do_txt, done_txt) in enumerate(_STAGE_TEMPLATES)
        ]
        default_secs = _default_sections(target_words, assignment_type)
        job_text = summary_job or f"Complete {assignment_name}"

        if self.llm is not None:
            try:
                prompt = (
                    f"{load_prompt('planner')}\n\n"
                    f"Assignment: {assignment_name} ({assignment_type}, {target_words} words)\n"
                    f"Job: {job_text}\n"
                    f"Criteria names: {', '.join(crits)}\n"
                    f"Fixed stages & shares: {[(s.name, s.share) for s in default_stages]}"
                )
                llm_out, _ = self.llm.generate_structured(
                    prompt,
                    PlannerPersonalisationLLM,
                    feature="make_plan",
                    model=self.config.main_model,
                )
                # Validate & repair stage shares to exact templates and section word sum
                stages_out: list[PlanStage] = []
                for tmpl, cand in zip(default_stages, llm_out.stages):
                    stages_out.append(
                        PlanStage(
                            name=tmpl.name,
                            share=tmpl.share,
                            do=strip_html(cand.do) or tmpl.do,
                            done=strip_html(cand.done) or tmpl.done,
                            crit=strip_html(cand.crit) if cand.crit in crits else tmpl.crit,
                        )
                    )
                if len(stages_out) != len(default_stages):
                    stages_out = default_stages

                secs = [[strip_html(n), max(50, int(w))] for n, w in llm_out.sections if n.strip()]
                if not secs:
                    secs = default_secs
                else:
                    diff = target_words - sum(w for _, w in secs)
                    if diff != 0:
                        longest_idx = max(range(len(secs)), key=lambda i: secs[i][1])
                        secs[longest_idx][1] = max(50, secs[longest_idx][1] + diff)

                return AssignmentPlan(
                    total_hours=total_hours,
                    job=strip_html(llm_out.job) or job_text,
                    stages=stages_out,
                    sections=secs,
                    start_date=start.isoformat(),
                    infeasible_warning=warning,
                )
            except Exception:
                pass

        return AssignmentPlan(
            total_hours=total_hours,
            job=job_text,
            stages=default_stages,
            sections=default_secs,
            start_date=start.isoformat(),
            infeasible_warning=warning,
            fallback_used=self.llm is not None,
        )

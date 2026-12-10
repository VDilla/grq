"""BriefAnalyzer: hybrid deterministic NLP + structured LLM breakdown with fallback."""
from __future__ import annotations

from typing import Optional

from briefly_ai.config import AIConfig
from briefly_ai.integrity.guard import strip_html
from briefly_ai.llm.client import LLMClient
from briefly_ai.nlp.extractors import (
    extract_due_date,
    extract_headings,
    extract_instruction_words,
    extract_referencing_style,
    extract_submission_format,
    extract_word_count,
)
from briefly_ai.pii import redact_pii
from briefly_ai.prompts import content_cache_key, load_prompt
from briefly_ai.schemas import BriefSummary, BriefSummaryLLM


class BriefAnalyzer:
    def __init__(self, llm: Optional[LLMClient] = None, config: Optional[AIConfig] = None):
        self.llm = llm
        self.config = config or AIConfig.from_env()

    def cache_key(self, text: str) -> str:
        return content_cache_key(redact_pii(text), "brief", self.config.main_model)

    def analyze(self, raw_text: str, *, assignment_name: str = "") -> BriefSummary:
        clean_text = redact_pii(raw_text or "")
        due_disp, due_iso = extract_due_date(clean_text)
        words_disp, _ = extract_word_count(clean_text)
        watch = extract_instruction_words(clean_text)
        sub_fmt = extract_submission_format(clean_text)
        ref_style = extract_referencing_style(clean_text)

        if self.llm is not None:
            try:
                prompt = (
                    f"{load_prompt('brief')}\n\n"
                    f"Assignment title: {assignment_name}\n"
                    f"<DOCUMENT_DATA>\n{clean_text[:18000]}\n</DOCUMENT_DATA>"
                )
                llm_out, _ = self.llm.generate_structured(
                    prompt,
                    BriefSummaryLLM,
                    feature="explain_brief",
                    model=self.config.main_model,
                )
                return BriefSummary(
                    job=strip_html(llm_out.job),
                    type=strip_html(llm_out.type),
                    words=words_disp,
                    due=due_disp,
                    steps=[strip_html(s) for s in llm_out.steps[:3]],
                    watch=watch,
                    requirements=[strip_html(r) for r in llm_out.requirements[:10]],
                    due_iso=due_iso,
                    submission_format=sub_fmt,
                    referencing_style=ref_style,
                )
            except Exception:
                pass

        # Rule-based fallback
        headings = extract_headings(clean_text)
        inferred_type = "essay" if "essay" in (assignment_name + " " + clean_text[:600]).lower() else "report"
        reqs = []
        if words_disp != "Not stated":
            reqs.append(f"Word count: {words_disp}")
        if sub_fmt:
            reqs.append(f"Format: {sub_fmt}")
        if ref_style:
            reqs.append(f"Referencing: {ref_style}")
        for h in headings[:4]:
            reqs.append(f"Include section: {h}")
        return BriefSummary(
            job=f"Complete a {words_disp if words_disp != 'Not stated' else ''} {inferred_type} following the brief requirements.".replace("  ", " ").strip(),
            type=inferred_type,
            words=words_disp,
            due=due_disp,
            steps=[
                "Read the brief and note the main question and word limit",
                "Check the marking criteria and gather your academic sources",
                "Plan your sections, write your draft, and check citations before submitting",
            ],
            watch=watch,
            requirements=reqs,
            due_iso=due_iso,
            submission_format=sub_fmt,
            referencing_style=ref_style,
            fallback_used=True,
            note="AI service unavailable; showing rule-based brief summary.",
        )

"""ReviewEngine: gaps-only draft review, deterministic metrics & code-computed score."""
from __future__ import annotations

import re
from typing import Optional

from briefly_ai.config import AIConfig
from briefly_ai.integrity.guard import strip_html
from briefly_ai.llm.client import LLMClient
from briefly_ai.nlp.extractors import count_citations, count_words, extract_headings, has_reference_list
from briefly_ai.pii import redact_pii
from briefly_ai.prompts import load_prompt
from briefly_ai.schemas import AssignmentReview, ReviewCriterion, ReviewLLM, ReviewRequirement

_REWRITE_HINT_RE = re.compile(
    r"\b(?:you\s+could\s+write|replace\s+with|try\s+writing|rewrite\s+as|suggested\s+sentence)\b",
    re.IGNORECASE,
)


def _has_long_verbatim_quote(note: str, draft_text: str, max_consecutive: int = 12) -> bool:
    note_words = re.findall(r"\w+", note.lower())
    if len(note_words) <= max_consecutive:
        return False
    draft_norm = " ".join(re.findall(r"\w+", draft_text.lower()))
    for i in range(len(note_words) - max_consecutive + 1):
        gram = " ".join(note_words[i : i + max_consecutive + 1])
        if gram in draft_norm:
            return True
    return False


def _sanitize_note(note: str, crit_name: str, draft_text: str) -> str:
    clean = strip_html(note)
    if _REWRITE_HINT_RE.search(clean) or _has_long_verbatim_quote(clean, draft_text):
        return f"Gap detected for {crit_name}; review this section against the rubric."
    return clean[:197] + "..." if len(clean) > 200 else clean


def compute_review_score(criteria: list[ReviewCriterion]) -> int:
    total = sum(
        c.weight if c.status == "met" else (c.weight * 0.5 if c.status == "part" else 0.0)
        for c in criteria
    )
    return max(0, min(100, round(total)))


class ReviewEngine:
    def __init__(self, llm: Optional[LLMClient] = None, config: Optional[AIConfig] = None):
        self.llm = llm
        self.config = config or AIConfig.from_env()

    def review(
        self,
        *,
        draft_text: str,
        brief_text: str,
        criteria: list[dict],
        requirements: Optional[list[str]] = None,
        word_limit: Optional[int] = None,
    ) -> AssignmentReview:
        clean_draft = redact_pii(draft_text or "")
        clean_brief = redact_pii(brief_text or "")
        wc = count_words(clean_draft)
        cites, cite_style = count_citations(clean_draft)
        ref_list = has_reference_list(clean_draft)
        headings = extract_headings(clean_draft)
        req_list = requirements or ["Follows brief structure", "Includes citations and reference list", "Meets word limit"]

        metrics_block = (
            f"Deterministic draft metrics (exact):\n"
            f"- Word count: {wc}" + (f" (target: {word_limit})" if word_limit else "") + "\n"
            f"- In-text citations detected: {cites} (style: {cite_style})\n"
            f"- Reference list present: {ref_list}\n"
            f"- Headings found: {', '.join(headings[:10]) or 'None detected'}\n"
        )

        if self.llm is not None:
            try:
                crit_desc = "\n".join(f"- {c['name']} ({c['weight']}%)" for c in criteria)
                req_desc = "\n".join(f"- {r}" for r in req_list)
                prompt = (
                    f"{load_prompt('review')}\n\n"
                    f"{metrics_block}\n"
                    f"Criteria:\n{crit_desc}\n\n"
                    f"Requirements:\n{req_desc}\n\n"
                    f"<BRIEF_DATA>\n{clean_brief[:8000]}\n</BRIEF_DATA>\n\n"
                    f"<DRAFT_DATA>\n{clean_draft[:14000]}\n</DRAFT_DATA>"
                )
                llm_out, _ = self.llm.generate_structured(
                    prompt,
                    ReviewLLM,
                    feature="review_final",
                    model=self.config.main_model,
                )
                llm_crit_map = {c.name.strip().lower(): c for c in llm_out.criteria}
                out_criteria: list[ReviewCriterion] = []
                for c in criteria:
                    match = llm_crit_map.get(c["name"].strip().lower())
                    status = match.status if match else "part"
                    raw_note = match.note if match else f"Check {c['name']} against the rubric."
                    out_criteria.append(
                        ReviewCriterion(
                            name=c["name"],
                            weight=int(c["weight"]),
                            status=status,
                            note=_sanitize_note(raw_note, c["name"], clean_draft),
                        )
                    )
                out_reqs = [
                    ReviewRequirement(text=strip_html(r.text), status=r.status)
                    for r in llm_out.requirements
                ] or [ReviewRequirement(text=r, status="part") for r in req_list]

                return AssignmentReview(
                    score=compute_review_score(out_criteria),
                    criteria=out_criteria,
                    requirements=out_reqs,
                    word_count=wc,
                    citation_count=cites,
                )
            except Exception:
                pass

        # Deterministic rule-based fallback
        out_criteria = []
        for c in criteria:
            cname = c["name"].lower()
            if "length" in cname or "word" in cname or "format" in cname:
                if word_limit and abs(wc - word_limit) <= word_limit * 0.1:
                    st, nt = "met", f"Draft is {wc} words, within 10% of the {word_limit}-word target."
                elif word_limit:
                    st, nt = "miss", f"Draft is {wc} words vs the {word_limit}-word target."
                else:
                    st, nt = "part", f"Draft has {wc} words; verify against brief."
            elif "referenc" in cname or "cit" in cname:
                if cites >= 3 and ref_list:
                    st, nt = "met", f"{cites} citations and a reference list were detected."
                elif cites > 0 or ref_list:
                    st, nt = "part", f"{cites} citations detected; reference list present: {ref_list}."
                else:
                    st, nt = "miss", "No in-text citations or reference list detected."
            else:
                st, nt = ("part" if wc >= 200 else "miss"), f"Check your draft sections for {c['name']}."
            out_criteria.append(ReviewCriterion(name=c["name"], weight=int(c["weight"]), status=st, note=nt[:200]))

        out_reqs = [
            ReviewRequirement(text=r, status="met" if ("reference" in r.lower() and ref_list) else "part")
            for r in req_list
        ]
        return AssignmentReview(
            score=compute_review_score(out_criteria),
            criteria=out_criteria,
            requirements=out_reqs,
            word_count=wc,
            citation_count=cites,
            fallback_used=True,
            note="AI service unavailable; showing deterministic draft checks.",
        )

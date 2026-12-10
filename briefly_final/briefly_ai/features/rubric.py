"""RubricAnalyzer: deterministic weight normalisation + plain-language criterion guidance."""
from __future__ import annotations

from typing import Optional

from briefly_ai.config import AIConfig
from briefly_ai.integrity.guard import strip_html
from briefly_ai.llm.client import LLMClient
from briefly_ai.nlp.rubric_parser import normalise_weights, parse_rubric_candidates
from briefly_ai.pii import redact_pii
from briefly_ai.prompts import content_cache_key, load_prompt
from briefly_ai.schemas import CriterionGuidanceListLLM, CriterionItem

_DEFAULT_CRITERIA = [
    {"name": "Analysis and understanding", "raw_weight": 40.0, "descriptor": ""},
    {"name": "Evidence and referencing", "raw_weight": 30.0, "descriptor": ""},
    {"name": "Structure and clarity", "raw_weight": 30.0, "descriptor": ""},
]


def _cap_words(text: str, max_words: int = 20) -> str:
    words = strip_html(text).split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]).rstrip(".,;:") + "."


class RubricAnalyzer:
    def __init__(self, llm: Optional[LLMClient] = None, config: Optional[AIConfig] = None):
        self.llm = llm
        self.config = config or AIConfig.from_env()

    def cache_key(self, text: str) -> str:
        return content_cache_key(redact_pii(text), "rubric", self.config.main_model)

    def analyze(
        self,
        raw_text: str,
        *,
        tables: Optional[list[list[list[str]]]] = None,
    ) -> list[CriterionItem]:
        clean_text = redact_pii(raw_text or "")
        candidates = parse_rubric_candidates(clean_text, tables=tables)
        if not candidates:
            candidates = list(_DEFAULT_CRITERIA)

        weights, inferred = normalise_weights([c.get("raw_weight") for c in candidates])
        names = [c["name"] for c in candidates]

        guidance_map: dict[str, tuple[str, str]] = {}
        if self.llm is not None:
            try:
                crit_list = "\n".join(f"- {n}" for n in names)
                prompt = (
                    f"{load_prompt('rubric')}\n\n"
                    f"Criteria to explain:\n{crit_list}\n\n"
                    f"<DOCUMENT_DATA>\n{clean_text[:18000]}\n</DOCUMENT_DATA>"
                )
                llm_out, _ = self.llm.generate_structured(
                    prompt,
                    CriterionGuidanceListLLM,
                    feature="extract_criteria",
                    model=self.config.main_model,
                )
                for item in llm_out.criteria:
                    guidance_map[item.name.strip().lower()] = (
                        _cap_words(item.top, 20),
                        _cap_words(item.lose, 20),
                    )
            except Exception:
                guidance_map = {}

        out: list[CriterionItem] = []
        for c, w in zip(candidates, weights):
            key = c["name"].strip().lower()
            top, lose = guidance_map.get(
                key,
                (
                    f"Shows clear, well-evidenced work for {c['name'].lower()}.",
                    f"Misses key points or lacks evidence for {c['name'].lower()}.",
                ),
            )
            out.append(
                CriterionItem(
                    name=strip_html(c["name"]),
                    weight=w,
                    top=top,
                    lose=lose,
                    weight_inferred=inferred,
                )
            )
        return out

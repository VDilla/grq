"""Pydantic v2 schemas matching the frozen Briefly payload shapes and internal types."""
from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class PageText(BaseModel):
    page: int
    text: str


class ParsedDocument(BaseModel):
    filename: str
    mime_type: str
    page_count: int
    text: str
    pages: list[PageText]
    tables: list[list[list[str]]] = Field(default_factory=list)
    used_ocr_fallback: bool = False


class BriefSummaryLLM(BaseModel):
    job: str
    type: Literal["report", "essay", "case study", "presentation", "reflection", "lab report", "project", "other"]
    steps: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)


class BriefSummary(BaseModel):
    job: str
    type: str
    words: str
    due: str
    steps: list[str] = Field(default_factory=list)
    watch: list[list[str]] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)
    due_iso: Optional[str] = None
    submission_format: Optional[str] = None
    referencing_style: Optional[str] = None
    fallback_used: bool = False
    note: Optional[str] = None


class CriterionGuidanceLLM(BaseModel):
    name: str
    top: str
    lose: str


class CriterionGuidanceListLLM(BaseModel):
    criteria: list[CriterionGuidanceLLM]


class CriterionItem(BaseModel):
    name: str
    weight: int = Field(ge=0, le=100)
    top: str
    lose: str
    weight_inferred: bool = False


class PlanStage(BaseModel):
    name: str
    share: float = Field(gt=0.0, le=1.0)
    do: str
    done: str
    crit: str


class PlannerPersonalisationLLM(BaseModel):
    job: str
    stages: list[PlanStage]
    sections: list[tuple[str, int]]


class AssignmentPlan(BaseModel):
    total_hours: int = Field(ge=1)
    job: str
    stages: list[PlanStage]
    sections: list[list]  # [[name, words], ...]
    start_date: str
    infeasible_warning: Optional[str] = None
    fallback_used: bool = False
    note: Optional[str] = None


class DocumentChunk(BaseModel):
    ord: int
    page: int
    section: str
    doc_kind: Literal["brief", "rubric", "notes", "final"]
    text: str


class RetrievedChunk(BaseModel):
    id: int
    doc_kind: str
    page: int
    section: str
    text: str
    score: float


class AskGroundedLLM(BaseModel):
    answerable: bool
    answer: str
    used_chunk_ids: list[int] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)


class AskResult(BaseModel):
    role: Literal["bot", "no"]
    text: str
    source: Optional[str] = None
    used_chunk_ids: list[int] = Field(default_factory=list)
    confidence: float = 0.0
    rewritten_query: Optional[str] = None


class ReviewCriterionLLM(BaseModel):
    name: str
    status: Literal["met", "part", "miss"]
    note: str


class ReviewRequirementLLM(BaseModel):
    text: str
    status: Literal["met", "part", "miss"]


class ReviewLLM(BaseModel):
    criteria: list[ReviewCriterionLLM]
    requirements: list[ReviewRequirementLLM]


class ReviewCriterion(BaseModel):
    name: str
    weight: int
    status: Literal["met", "part", "miss"]
    note: str


class ReviewRequirement(BaseModel):
    text: str
    status: Literal["met", "part", "miss"]


class AssignmentReview(BaseModel):
    score: int = Field(ge=0, le=100)
    criteria: list[ReviewCriterion]
    requirements: list[ReviewRequirement]
    word_count: int = 0
    citation_count: int = 0
    fallback_used: bool = False
    note: Optional[str] = None


class IntegrityCheckLLM(BaseModel):
    is_writing_request: bool
    reason: str = ""


class LLMUsage(BaseModel):
    feature: str
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    status: str = "ok"

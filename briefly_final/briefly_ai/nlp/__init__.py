"""Deterministic NLP extractors, instruction-word lexicon, and rubric parser."""

from briefly_ai.nlp.extractors import (
    count_citations,
    count_words,
    extract_due_date,
    extract_headings,
    extract_instruction_words,
    extract_referencing_style,
    extract_submission_format,
    extract_word_count,
    has_reference_list,
)
from briefly_ai.nlp.rubric_parser import normalise_weights, parse_rubric_candidates

__all__ = [
    "count_citations",
    "count_words",
    "extract_due_date",
    "extract_headings",
    "extract_instruction_words",
    "extract_referencing_style",
    "extract_submission_format",
    "extract_word_count",
    "has_reference_list",
    "normalise_weights",
    "parse_rubric_candidates",
]

from __future__ import annotations

from briefly_ai.nlp.extractors import (
    count_citations,
    count_words,
    extract_due_date,
    extract_instruction_words,
    extract_referencing_style,
    extract_word_count,
    has_reference_list,
)


def test_instruction_words_from_lexicon_only():
    watch = extract_instruction_words("Analyse the case, compare two models, and critically evaluate.")
    terms = [w[0] for w in watch]
    assert "Analyse" in terms
    assert "Compare" in terms
    assert "Critically" in terms
    assert "Evaluate" in terms
    for _, meaning in watch:
        assert len(meaning.split()) <= 15
        assert meaning.endswith(".")


def test_due_date_extraction_explicit_and_unresolved():
    disp1, iso1 = extract_due_date("Submission deadline: 14th of November 2026 at 5pm.")
    assert iso1 == "2026-11-14"
    assert "14 Nov 2026" == disp1

    disp2, iso2 = extract_due_date("Due: 14 Nov")
    assert iso2 is None
    assert "14 Nov" in disp2

    disp3, iso3 = extract_due_date("Due: Friday week 8")
    assert iso3 is None
    assert "week 8" in disp3.lower()


def test_word_count_and_citations():
    disp, target = extract_word_count("Word limit: 2,000 words (+/- 10%) using APA 7th.")
    assert target == 2000
    assert "2,000" in disp
    assert "10%" in disp
    assert extract_referencing_style("Use APA 7th referencing") == "APA 7th"

    draft = "AI helps hospitals (Smith, 2024; Lee & Patel, 2025).\n\nReferences\nSmith (2024)."
    assert count_words(draft) >= 10
    cites, style = count_citations(draft)
    assert cites >= 1
    assert style == "author-year"
    assert has_reference_list(draft) is True

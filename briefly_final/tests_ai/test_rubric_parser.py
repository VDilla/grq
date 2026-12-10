from __future__ import annotations

from briefly_ai.nlp.rubric_parser import normalise_weights, parse_rubric_candidates


def test_normalise_weights_always_sums_to_100():
    for raw in [
        [33.3, 33.3, 33.3],
        [10, 20, 30],
        [None, None, None],
        [15, None, 25],
        [7, 11, 13, 19, 23],
    ]:
        weights, _ = normalise_weights(raw)
        assert sum(weights) == 100
        assert all(isinstance(w, int) and w > 0 for w in weights)


def test_inferred_flag_when_no_weights():
    weights, inferred = normalise_weights([None, None, None, None])
    assert inferred is True
    assert weights == [25, 25, 25, 25]


def test_parse_rubric_from_table_and_text():
    tables = [[["Criterion", "Marks"], ["Analysis", "30%"], ["Evidence", "20%"], ["Clarity", "50%"]]]
    cands = parse_rubric_candidates("", tables=tables)
    assert [c["name"] for c in cands] == ["Analysis", "Evidence", "Clarity"]

    text_cands = parse_rubric_candidates("1. Argument (40%)\n2. Evidence (35%)\n3. Style (25%)")
    assert len(text_cands) == 3
    w, inf = normalise_weights([c["raw_weight"] for c in text_cands])
    assert w == [40, 35, 25]
    assert inf is False

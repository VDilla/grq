from __future__ import annotations

from datetime import date

from briefly_ai.features.planner import Planner


def test_planner_shares_and_hours_conserved():
    planner = Planner(llm=None)
    plan = planner.build_plan(
        assignment_name="AI Report",
        size="Medium",
        due_iso="2026-12-20",
        hours_per_week="2",
        word_target=2000,
        assignment_type="report",
        criteria_names=["Analysis", "Comparison"],
        today=date(2026, 12, 4),
    )
    assert abs(sum(s.share for s in plan.stages) - 1.0) < 1e-6
    assert sum(w for _, w in plan.sections) == 2000
    assert plan.start_date == "2026-12-04"
    assert plan.infeasible_warning is not None
    assert plan.total_hours == 18

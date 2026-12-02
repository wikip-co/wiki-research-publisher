from __future__ import annotations

from pathlib import Path

from wiki_research_publisher.distill import (
    append_distilled_rule,
    evaluate_regression_gate,
    run_skill_distillation,
)
from wiki_research_publisher.revise import build_revision_prompt


class _TeacherStub:
    def __init__(self, rule: str) -> None:
        self._rule = rule

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict:
        return {"rule": self._rule}


def test_regression_gate_blocks_regressions_and_promotes_net_gains(tmp_path: Path) -> None:
    ok, reason, b, c = evaluate_regression_gate(
        baseline_scores=[True, False, False],
        candidate_scores=[True, True, False],
    )
    assert ok is True
    assert reason == "improved_without_regressions"
    assert c > b

    ok2, reason2, _, _ = evaluate_regression_gate(
        baseline_scores=[True, False],
        candidate_scores=[False, True],
    )
    assert ok2 is False
    assert "regression" in reason2

    skill_file = tmp_path / "skill.md"
    skill_file.write_text(
        "# Skill\n<!-- DISTILLED_LESSONS_START -->\n<!-- DISTILLED_LESSONS_END -->\n",
        encoding="utf-8",
    )
    ledger = tmp_path / "ledger.jsonl"

    cases = [{"id": 1}, {"id": 2}]

    def fake_eval(case: dict, skill_md: str) -> bool:
        if case["id"] == 1:
            return True
        return "explicitly name species" in skill_md.lower()

    report = run_skill_distillation(
        skill_path=skill_file,
        teacher=_TeacherStub("Always explicitly name species in preclinical bullets."),
        initial_diff="- Lowered glucose.",
        merged_diff="- In diabetic mice, lowered glucose.",
        cases=cases,
        evaluator=fake_eval,
        promote=True,
        ledger_path=ledger,
    )
    assert report.promoted is True
    assert report.baseline_pass_rate == 0.5
    assert report.candidate_pass_rate == 1.0
    assert "Always explicitly name species" in skill_file.read_text(encoding="utf-8")
    assert ledger.is_file()


def test_append_distilled_rule_deduplicates() -> None:
    base = "# Skill\n<!-- DISTILLED_LESSONS_START -->\n<!-- DISTILLED_LESSONS_END -->\n"
    once = append_distilled_rule(base, "Keep bullets concise.")
    twice = append_distilled_rule(once, "Keep bullets concise.")
    assert once == twice


def test_build_revision_prompt_filters_bot_summary_comments() -> None:
    prompt = build_revision_prompt(
        {
            "number": 7,
            "title": "Add Ginger study",
            "reviews": [{"state": "CHANGES_REQUESTED", "body": "Please add dosage in mg."}],
            "comments": [{"body": "<!-- pr-revise-summary --> automated note"}],
            "diff": "+- Ginger reduced nausea.[^1]",
        }
    )
    assert "Please add dosage in mg." in prompt
    assert "pr-revise-summary" not in prompt

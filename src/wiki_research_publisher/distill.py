"""Regression-gated teacher-student skill distillation (`distill-pr`)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .errors import ConfigurationError
from .llm import JSONLLMClient
from .models import DistillReport

START_MARKER = "<!-- DISTILLED_LESSONS_START -->"
END_MARKER = "<!-- DISTILLED_LESSONS_END -->"


def append_distilled_rule(skill_markdown: str, rule_text: str) -> str:
    """Insert a generalized rule cleanly inside DISTILLED_LESSONS markers without duplicating."""
    cleaned_rule = rule_text.strip().lstrip("- ").strip()
    if not cleaned_rule:
        return skill_markdown
    bullet = f"- {cleaned_rule}"
    if cleaned_rule.lower() in skill_markdown.lower():
        return skill_markdown

    if START_MARKER in skill_markdown and END_MARKER in skill_markdown:
        before, rest = skill_markdown.split(START_MARKER, 1)
        middle, after = rest.split(END_MARKER, 1)
        new_middle = f"{middle.rstrip()}\n{bullet}\n"
        return f"{before}{START_MARKER}{new_middle}{END_MARKER}{after}"

    return f"{skill_markdown.rstrip()}\n\n{START_MARKER}\n{bullet}\n{END_MARKER}\n"


def propose_generalized_rule(
    teacher: JSONLLMClient,
    *,
    initial_diff: str,
    merged_diff: str,
    current_skill: str,
) -> str:
    """Ask a teacher LLM to distill one concise, generalizable editorial rule from a human PR revision."""
    system_prompt = (
        "You distill human editorial corrections into ONE concise, generalizable rule (max 220 chars) "
        "that prevents the same mistake across future papers. Do not mention specific paper titles or PR numbers. "
        'Return JSON: {"rule": "..."}'
    )
    user_prompt = (
        f"CURRENT_SKILL:\n{current_skill[:4000]}\n\n"
        f"INITIAL_AI_DIFF:\n{initial_diff[:4000]}\n\n"
        f"HUMAN_APPROVED_DIFF:\n{merged_diff[:4000]}"
    )
    response = teacher.complete_json(system_prompt, user_prompt)
    return str(response.get("rule") or "").strip()


def evaluate_regression_gate(
    *,
    baseline_scores: list[bool],
    candidate_scores: list[bool],
) -> tuple[bool, str, float, float]:
    """Deterministically gate skill promotion: no regressions on passing cases AND net improvement."""
    if not baseline_scores or len(baseline_scores) != len(candidate_scores):
        return False, "invalid_regression_vectors", 0.0, 0.0

    n = len(baseline_scores)
    base_rate = round(sum(baseline_scores) / n, 4)
    cand_rate = round(sum(candidate_scores) / n, 4)

    regressions = [
        idx
        for idx, (b, c) in enumerate(zip(baseline_scores, candidate_scores, strict=True))
        if b and not c
    ]
    if regressions:
        return False, f"regression_on_cases:{regressions}", base_rate, cand_rate
    if cand_rate <= base_rate:
        return False, "no_net_improvement", base_rate, cand_rate
    return True, "improved_without_regressions", base_rate, cand_rate


def evaluate_student(
    case: dict[str, Any],
    skill_md: str,
    student: JSONLLMClient,
    *,
    policy_path: Path | None = None,
) -> bool:
    """Actually redraft with each skill. A valid skip cannot pass a positive case."""
    from .models import DraftPlan, SourcePacket
    from .prompts import compose_draft_prompts
    from .validate import normalize_draft_plan, validate_draft_plan

    packet = SourcePacket.from_dict(case["packet"])
    expected = case.get("expected") or case["plan"]
    system, user = compose_draft_prompts(
        packet,
        candidates=case.get("candidates", []),
        policy_path=policy_path,
        skill_text=skill_md,
        domain=case.get("domain", ""),
    )
    raw = student.complete_json(system, user)
    if raw.get("action") != expected["action"]:
        return False
    plan = normalize_draft_plan(DraftPlan.from_dict(raw), packet)
    if plan.action == "skip":
        return bool(plan.skip_reason)
    if plan.target_path != expected["target_path"] or not validate_draft_plan(plan, packet).valid:
        return False
    text = " ".join(b.text for b in plan.bullets).casefold()
    return (all(t.casefold() in text for t in case.get("required", []))
            and not any(t.casefold() in text for t in case.get("forbidden", [])))


def run_skill_distillation(
    *,
    skill_path: Path,
    teacher: JSONLLMClient,
    initial_diff: str,
    merged_diff: str,
    cases: list[dict[str, Any]],
    evaluator: Callable[[dict[str, Any], str], bool],
    promote: bool = False,
    ledger_path: Path | None = None,
) -> DistillReport:
    """Propose a distilled rule, evaluate candidate skill across regression cases, and optionally promote."""
    target_skill = skill_path.expanduser().resolve()
    if not target_skill.is_file():
        raise ConfigurationError(f"Skill file not found: {target_skill}")

    current_skill = target_skill.read_text(encoding="utf-8")
    proposed_rule = propose_generalized_rule(
        teacher,
        initial_diff=initial_diff,
        merged_diff=merged_diff,
        current_skill=current_skill,
    )
    if not proposed_rule:
        return DistillReport(
            proposed_rule="",
            baseline_pass_rate=0.0,
            candidate_pass_rate=0.0,
            promoted=False,
            reason="teacher_returned_empty_rule",
            cases_evaluated=len(cases),
            skill_path=str(target_skill),
        )

    candidate_skill = append_distilled_rule(current_skill, proposed_rule)
    baseline_scores = [bool(evaluator(case, current_skill)) for case in cases]
    candidate_scores = [bool(evaluator(case, candidate_skill)) for case in cases]

    passed_gate, reason, base_rate, cand_rate = evaluate_regression_gate(
        baseline_scores=baseline_scores,
        candidate_scores=candidate_scores,
    )
    actually_promoted = False
    if passed_gate and promote:
        if target_skill.read_text(encoding="utf-8") != current_skill:
            raise ConfigurationError("Skill changed during evaluation")
        target_skill.write_text(candidate_skill, encoding="utf-8")
        actually_promoted = True

    report = DistillReport(
        proposed_rule=proposed_rule,
        baseline_pass_rate=base_rate,
        candidate_pass_rate=cand_rate,
        promoted=actually_promoted,
        reason=reason,
        cases_evaluated=len(cases),
        skill_path=str(target_skill),
    )
    if ledger_path is not None:
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with ledger_path.open("a", encoding="utf-8") as handle:
            entry = dict(report.to_dict(), baseline_sha256=hashlib.sha256(current_skill.encode()).hexdigest(),
                         candidate_sha256=hashlib.sha256(candidate_skill.encode()).hexdigest(),
                         baseline_scores=baseline_scores, candidate_scores=candidate_scores)
            handle.write(json.dumps(entry) + "\n")
    return report

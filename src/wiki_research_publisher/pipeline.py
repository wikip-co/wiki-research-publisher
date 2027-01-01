"""Clean end-to-end draft and publish pipeline orchestrator."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from .config import PublisherConfig
from .errors import GitPRError, PlanValidationError, RenderError
from .git_pr import find_open_pr_duplicate, publish_markdown_to_draft_pr
from .llm import JSONLLMClient, OpenAICompatibleClient
from .models import DraftPlan, PublishResult, SourcePacket, ValidationReport
from .prompts import compose_draft_prompts
from .render import apply_draft_plan, validate_rendered_markdown
from .validate import normalize_draft_plan, validate_draft_plan


def _discover_simple_candidates(repo_root: Path, domain: str = "", limit: int = 8, title: str = "") -> list[dict[str, Any]]:
    scan_root = (repo_root / domain).resolve() if domain else repo_root.resolve()
    if not scan_root.is_dir():
        return []
    candidates: list[dict[str, Any]] = []
    for md in sorted(scan_root.rglob("*.md")):
        if any(part.startswith(".") for part in md.relative_to(repo_root).parts[:-1]):
            continue
        candidates.append(
            {
                "path": md.relative_to(repo_root).as_posix(),
                "title": md.stem,
            }
        )
    words = set(re.findall(r"\w+", title.casefold()))
    candidates.sort(key=lambda item: -len(words.intersection(re.findall(r"\w+", item["title"].casefold()))))
    return candidates[:limit]


def run_draft(
    packet: SourcePacket,
    *,
    repo_root: Path,
    config: PublisherConfig | None = None,
    llm_client: JSONLLMClient | None = None,
    precomputed_plan: DraftPlan | dict[str, Any] | None = None,
    candidates: list[dict[str, Any]] | None = None,
    domain: str = "",
    include_provenance: bool = False,
) -> tuple[DraftPlan, PublishResult]:
    """Run drafting (LLM or precomputed DraftPlan) + deterministic normalization, validation, and rendering."""
    cfg = config or PublisherConfig()
    root = repo_root.expanduser().resolve()

    if precomputed_plan is not None:
        raw_plan = (
            precomputed_plan
            if isinstance(precomputed_plan, DraftPlan)
            else DraftPlan.from_dict(precomputed_plan)
        )
    else:
        client = llm_client or OpenAICompatibleClient(cfg)
        cand_list = candidates if candidates is not None else _discover_simple_candidates(root, domain=domain, title=packet.title)
        existing_excerpt = ""
        if cand_list:
            first_path = root / cand_list[0]["path"]
            if root in first_path.resolve().parents and first_path.is_file():
                existing_excerpt = first_path.read_text(encoding="utf-8", errors="replace")

        sys_prompt, usr_prompt = compose_draft_prompts(
            packet,
            candidates=cand_list,
            existing_article_excerpt=existing_excerpt,
            policy_path=cfg.policy_path,
            skill_path=cfg.skill_path,
            domain=domain,
        )
        response = client.complete_json(sys_prompt, usr_prompt)
        if packet.archive_sha256 and response.get("_salvaged_truncated_json"):
            raise PlanValidationError("Incomplete model response requires review")
        raw_plan = DraftPlan.from_dict(response)

    plan = normalize_draft_plan(raw_plan, packet)
    val = validate_draft_plan(plan, packet)

    if plan.action == "skip" or not val.valid:
        return plan, PublishResult(
            action=plan.action,
            target_path=plan.target_path,
            target_entity=plan.target_entity,
            footnote_num=0,
            bullet_count=len(plan.bullets),
            validation=val,
            rendered_markdown="",
        )

    target_file = (root / plan.target_path).resolve()
    if root not in target_file.parents:
        raise PlanValidationError(f"Target path escapes repository root: {plan.target_path}")
    if domain and (root / domain).resolve() not in target_file.parents:
        raise PlanValidationError("Target outside requested domain")
    if target_file.is_file() != (plan.action == "update_existing"):
        raise PlanValidationError("Action does not match target existence")
    existing_md = target_file.read_text(encoding="utf-8") if target_file.is_file() else None
    baseline_render_errors = set(validate_rendered_markdown(existing_md)) if existing_md else set()

    rendered, fn_num, diff = apply_draft_plan(
        existing_md,
        plan,
        packet,
        include_provenance=include_provenance,
    )
    render_errors = validate_rendered_markdown(rendered)
    new_render_errors = [e for e in render_errors if e not in baseline_render_errors]
    preexisting_render_warnings = [
        f"preexisting_{e}" for e in render_errors if e in baseline_render_errors
    ]
    if new_render_errors or preexisting_render_warnings:
        val = ValidationReport(
            valid=val.valid and not new_render_errors,
            errors=[*val.errors, *new_render_errors],
            warnings=[*val.warnings, *preexisting_render_warnings],
        )

    return plan, PublishResult(
        action=plan.action,
        target_path=plan.target_path,
        target_entity=plan.target_entity,
        footnote_num=fn_num,
        bullet_count=len(plan.bullets),
        validation=val,
        rendered_markdown=rendered,
        diff=diff,
    )


# @lat: [[lat.md/operation#Validate a plan and inspect its patch]]
def run_publish(
    packet: SourcePacket,
    *,
    repo_root: Path,
    config: PublisherConfig | None = None,
    llm_client: JSONLLMClient | None = None,
    precomputed_plan: DraftPlan | dict[str, Any] | None = None,
    candidates: list[dict[str, Any]] | None = None,
    domain: str = "",
    base_branch: str = "main",
    push_and_pr: bool = True,
    draft_pr: bool = True,
    expected_diff_sha256: str = "",
    repo_slug: str | None = None,
    include_provenance: bool = False,
) -> PublishResult:
    """Draft, validate, check open PR duplicates, commit in isolated worktree, and open draft PR."""
    root = repo_root.expanduser().resolve()

    plan, draft_res = run_draft(
        packet,
        repo_root=root,
        config=config,
        llm_client=llm_client,
        precomputed_plan=precomputed_plan,
        candidates=candidates,
        domain=domain,
        include_provenance=include_provenance,
    )
    if plan.action == "skip":
        return draft_res
    if not draft_res.validation.valid:
        raise PlanValidationError(
            f"Draft plan failed validation: {', '.join(draft_res.validation.errors)}",
            details={"validation": draft_res.validation.to_dict()},
        )
    if not draft_res.rendered_markdown:
        raise RenderError("Draft succeeded without rendered Markdown output")

    if expected_diff_sha256 and hashlib.sha256(draft_res.diff.encode()).hexdigest() != expected_diff_sha256:
        raise PlanValidationError("Rendered diff changed after review")

    if push_and_pr:
        dup = find_open_pr_duplicate(root, [packet.doi, packet.url], repo_slug=repo_slug, target_path=plan.target_path)
        if dup is not None:
            raise GitPRError(
                f"Duplicate open PR #{dup['number']} already covers {dup['matched']}: {dup['url']}",
                details={"duplicate_pr": dup},
            )

    pr_title = f"Add research on {plan.target_entity}: {packet.title[:72]}"
    pr_body = (
        f"Automated grounded research update for **{plan.target_entity}**.\n\n"
        f"- **Target:** `{plan.target_path}`\n"
        f"- **Source:** {packet.title}\n"
        f"- **DOI / URL:** {packet.doi or packet.url}\n"
        f"- **Evidence:** {packet.coverage or 'unspecified'} ({packet.subject_scope or 'unspecified'})\n"
        f"- **Archive SHA-256:** {packet.archive_sha256 or 'unavailable'}\n"
        f"- **Bullets added:** {draft_res.bullet_count} (footnote `[^{draft_res.footnote_num}]`)\n"
    )
    git_res = publish_markdown_to_draft_pr(
        root,
        target_rel_path=plan.target_path,
        rendered_markdown=draft_res.rendered_markdown,
        commit_message=pr_title,
        pr_title=pr_title,
        pr_body=pr_body,
        base_branch=base_branch,
        push_and_pr=push_and_pr,
        draft=draft_pr,
        repo_slug=repo_slug,
    )
    is_published = bool(push_and_pr and git_res["pr_url"])
    return PublishResult(
        action=draft_res.action,
        target_path=draft_res.target_path,
        target_entity=draft_res.target_entity,
        footnote_num=draft_res.footnote_num,
        bullet_count=draft_res.bullet_count,
        validation=draft_res.validation,
        rendered_markdown=draft_res.rendered_markdown,
        diff=draft_res.diff,
        branch=git_res["branch"],
        commit_sha=git_res["commit_sha"],
        pr_url=git_res["pr_url"],
        published=is_published,
        local_commit=bool(git_res["commit_sha"]),
    )

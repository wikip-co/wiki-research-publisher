from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import replace
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from .config import PublisherConfig
from .distill import evaluate_student, run_skill_distillation
from .errors import PublisherError
from .git_pr import find_open_pr_duplicate
from .llm import AgentCLIClient, JSONLLMClient, OpenAICompatibleClient
from .models import DraftPlan, SourcePacket
from .pipeline import run_draft, run_publish
from .revise import revise_pull_request
from .validate import normalize_draft_plan, validate_draft_plan


def _package_version() -> str:
    try:
        return version("wiki-research-publisher")
    except PackageNotFoundError:
        return "0.1.0"


def _emit_json(payload: dict[str, Any], *, compact: bool, stream: Any) -> None:
    if compact:
        print(json.dumps(payload, separators=(",", ":")), file=stream)
    else:
        print(json.dumps(payload, indent=2), file=stream)


def _load_packet(path: str) -> SourcePacket:
    raw = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("result"), dict):
        # Accept direct scholar-scraper CLI JSON envelopes seamlessly
        raw = raw["result"]
    return SourcePacket.from_dict(raw)


def _load_plan(path: str) -> DraftPlan:
    raw = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("result"), dict) and isinstance(raw["result"].get("plan"), dict):
        # Accept validate-plan / draft CLI JSON envelopes seamlessly
        raw = raw["result"]["plan"]
    return DraftPlan.from_dict(raw)


def _select_client(backend: str, cfg: PublisherConfig) -> JSONLLMClient:
    if backend == "local":
        return OpenAICompatibleClient(cfg)
    return AgentCLIClient(backend, cfg)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--env-file", default=argparse.SUPPRESS, help="Optional .env file.")
    common.add_argument("--policy", default=argparse.SUPPRESS, help="Path to editorial policy Markdown file.")
    common.add_argument("--skill", default=argparse.SUPPRESS, help="Path to distilled skill Markdown file.")
    common.add_argument("--compact", action="store_true", default=argparse.SUPPRESS, help="Compact JSON output.")

    parser = argparse.ArgumentParser(
        prog="wiki-research-publisher",
        description="Policy-driven LLM research extraction, validation, draft-PR publishing, revision, and skill distillation.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {_package_version()}")
    parser.add_argument("--env-file", default=None, help="Optional .env file.")
    parser.add_argument("--policy", default=None, help="Path to editorial policy Markdown file.")
    parser.add_argument("--skill", default=None, help="Path to distilled skill Markdown file.")
    parser.add_argument("--compact", action="store_true", default=False, help="Compact JSON output.")

    sub = parser.add_subparsers(dest="command", required=True)

    # draft
    draft_p = sub.add_parser("draft", parents=[common], help="Dry-run LLM extraction, validation, and Markdown diff.")
    draft_p.add_argument("--check-open-pr", action="store_true", help="Check for open DOI or target conflicts before sharing.")
    draft_p.add_argument("--packet", required=True, help="Path to source packet JSON (e.g. from scholar-scraper).")
    draft_p.add_argument("--repo", required=True, help="Target Markdown wiki repository root.")
    draft_p.add_argument("--domain", default="", help="Optional top-level subdirectory scope.")
    draft_p.add_argument("--candidates-json", help="Optional JSON file of pre-ranked candidate wiki pages.")
    draft_p.add_argument("--plan", help="Optional pre-authored DraftPlan JSON (skips LLM call; validates & renders deterministically).")
    draft_p.add_argument("--backend", default="local", choices=("local", "codex", "claude", "grok", "agy", "freehand"))
    draft_p.add_argument("--provenance", action="store_true", help="Include inline HTML provenance comments.")

    # publish
    pub_p = sub.add_parser("publish", parents=[common], help="Draft, validate, commit in isolated worktree, and open draft PR.")
    pub_p.add_argument("--packet", required=True, help="Path to source packet JSON.")
    pub_p.add_argument("--repo", required=True, help="Target Markdown wiki repository root.")
    pub_p.add_argument("--domain", default="", help="Optional top-level subdirectory scope.")
    pub_p.add_argument("--candidates-json", help="Optional JSON file of pre-ranked candidate wiki pages.")
    pub_p.add_argument("--plan", help="Optional pre-authored DraftPlan JSON (skips LLM call; validates, renders, commits, and opens PR).")
    pub_p.add_argument("--backend", default="local", choices=("local", "codex", "claude", "grok", "agy", "freehand"))
    pub_p.add_argument("--base-branch", default="main")
    pub_p.add_argument("--repo-slug", help="Optional GitHub owner/repo slug for gh CLI.")
    pub_p.add_argument("--local-only", action="store_true", help="Commit to isolated branch without pushing or opening PR.")
    pub_p.add_argument("--expected-diff-sha256", default="", help="Stop before any git write if the approved diff changed.")
    pub_p.add_argument("--ready", action="store_true", help="Open PR as ready-for-review instead of draft.")
    pub_p.add_argument("--provenance", action="store_true", help="Include inline HTML provenance comments.")

    # validate-plan
    val_p = sub.add_parser("validate-plan", parents=[common], help="Deterministically normalize and validate a DraftPlan JSON against a source packet.")
    val_p.add_argument("--packet", required=True, help="Path to source packet JSON.")
    val_p.add_argument("--plan", required=True, help="Path to DraftPlan JSON.")

    # revise-pr
    rev_p = sub.add_parser("revise-pr", parents=[common], help="Apply human PR review feedback in an isolated worktree.")
    rev_p.add_argument("--repo", required=True, help="Local clone of target wiki repository.")
    rev_p.add_argument("--repo-slug", required=True, help="GitHub owner/repo slug.")
    rev_p.add_argument("--pr", required=True, type=int, help="Pull Request number.")
    rev_p.add_argument("--backend", default="codex", choices=("codex", "claude", "grok", "agy", "freehand"))
    rev_p.add_argument("--publish", action="store_true", help="Commit and push revision back to the PR branch.")
    rev_p.add_argument("--trace-dir", help="Optional directory to write RevisionTrace JSON.")
    rev_p.add_argument(
        "--trusted-reviewers",
        help="Comma-separated GitHub logins allowed to steer revisions (defaults to PUBLISHER_TRUSTED_REVIEWERS or repo owner).",
    )
    rev_p.add_argument("--packet", help="Optional source packet JSON for re-validating evidence grounding.")
    rev_p.add_argument("--plan", help="Optional DraftPlan JSON for re-validating against --packet.")

    # distill-pr
    dis_p = sub.add_parser("distill-pr", parents=[common], help="Propose and regression-gate a distilled editorial rule from a human-revised PR.")
    dis_p.add_argument("--initial-diff", required=True, help="Path to initial AI diff file.")
    dis_p.add_argument("--merged-diff", required=True, help="Path to human-approved merged diff file.")
    dis_p.add_argument("--cases-json", required=True, help="Path to JSON regression cases file.")
    dis_p.add_argument("--teacher", default="codex", choices=("local", "codex", "claude", "grok", "agy", "freehand"))
    dis_p.add_argument("--promote", action="store_true", help="Promote candidate rule to --skill if regression gate passes.")
    dis_p.add_argument("--ledger", help="Optional JSONL ledger path for recording distillation runs.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    compact: bool = args.compact

    try:
        base_cfg = PublisherConfig.from_env(env_file=args.env_file)
        cfg = replace(
            base_cfg,
            policy_path=Path(args.policy).expanduser() if args.policy else base_cfg.policy_path,
            skill_path=Path(args.skill).expanduser() if args.skill else base_cfg.skill_path,
        )

        if args.command == "validate-plan":
            packet = _load_packet(args.packet)
            plan = normalize_draft_plan(_load_plan(args.plan), packet)
            report = validate_draft_plan(plan, packet)
            _emit_json(
                {
                    "ok": report.valid,
                    "result": {"plan": plan.to_dict(), "validation": report.to_dict()},
                },
                compact=compact,
                stream=sys.stdout,
            )
            return 0 if report.valid else 1

        if args.command == "draft":
            packet = _load_packet(args.packet)
            candidates = (
                json.loads(Path(args.candidates_json).expanduser().read_text(encoding="utf-8"))
                if args.candidates_json
                else None
            )
            precomputed = _load_plan(args.plan) if args.plan else None
            plan, res = run_draft(
                packet,
                repo_root=Path(args.repo),
                config=cfg,
                llm_client=None if precomputed is not None else _select_client(args.backend, cfg),
                precomputed_plan=precomputed,
                candidates=candidates,
                domain=args.domain,
                include_provenance=args.provenance,
            )
            if args.check_open_pr and res.validation.valid:
                duplicate = find_open_pr_duplicate(Path(args.repo), [packet.doi, packet.url], target_path=plan.target_path)
                if duplicate:
                    _emit_json({"ok": False, "details": {"duplicate_pr": duplicate}}, compact=compact, stream=sys.stdout)
                    return 1
            _emit_json(
                {"ok": res.validation.valid, "result": {"plan": plan.to_dict(), "publish": res.to_dict()}},
                compact=compact,
                stream=sys.stdout,
            )
            return 0 if res.validation.valid else 1

        if args.command == "publish":
            receipt = os.environ.get("RESEARCH_PUBLISH_RECEIPT")
            if receipt and Path(receipt).exists():
                raise PublisherError("This batch item already has a publication receipt")
            packet = _load_packet(args.packet)
            candidates = (
                json.loads(Path(args.candidates_json).expanduser().read_text(encoding="utf-8"))
                if args.candidates_json
                else None
            )
            precomputed = _load_plan(args.plan) if args.plan else None
            res = run_publish(
                packet,
                repo_root=Path(args.repo),
                config=cfg,
                llm_client=None if precomputed is not None else _select_client(args.backend, cfg),
                precomputed_plan=precomputed,
                candidates=candidates,
                domain=args.domain,
                base_branch=args.base_branch,
                expected_diff_sha256=args.expected_diff_sha256,
                push_and_pr=not args.local_only,
                draft_pr=not args.ready,
                repo_slug=args.repo_slug,
                include_provenance=args.provenance,
            )
            if receipt:
                # One private path per article. Never replace a prior publication record.
                data = res.to_dict()
                data.pop("diff", None)
                data["published"] = bool(res.pr_url and res.published)
                data["local_only"] = args.local_only
                data["doi"] = packet.doi
                data["url"] = packet.url
                if precomputed is not None and res.action == "skip":
                    data["skip_reason"] = precomputed.skip_reason
                with Path(receipt).open("x", encoding="utf-8") as output:
                    json.dump(data, output)
            _emit_json({"ok": True, "result": res.to_dict()}, compact=compact, stream=sys.stdout)
            return 0

        if args.command == "revise-pr":
            trusted = (
                [r.strip() for r in args.trusted_reviewers.split(",") if r.strip()]
                if args.trusted_reviewers
                else None
            )
            packet = _load_packet(args.packet) if args.packet else None
            plan = _load_plan(args.plan) if args.plan else None
            trace = revise_pull_request(
                Path(args.repo),
                repo_slug=args.repo_slug,
                pr_number=args.pr,
                backend=args.backend,
                config=cfg,
                publish=args.publish,
                trace_dir=Path(args.trace_dir).expanduser() if args.trace_dir else None,
                trusted_reviewers=trusted,
                packet=packet,
                plan=plan,
            )
            _emit_json(
                {"ok": not trace.validation_errors, "result": trace.to_dict()},
                compact=compact,
                stream=sys.stdout,
            )
            return 0 if not trace.validation_errors else 1

        if args.command == "distill-pr":
            if not cfg.skill_path:
                raise PublisherError("--skill (or PUBLISHER_SKILL_PATH) is required for distill-pr")
            cases = json.loads(Path(args.cases_json).expanduser().read_text(encoding="utf-8"))
            initial_diff = Path(args.initial_diff).expanduser().read_text(encoding="utf-8")
            merged_diff = Path(args.merged_diff).expanduser().read_text(encoding="utf-8")

            student = _select_client("local", cfg)
            report = run_skill_distillation(
                skill_path=cfg.skill_path,
                teacher=_select_client(args.teacher, cfg),
                initial_diff=initial_diff,
                merged_diff=merged_diff,
                cases=cases,
                evaluator=lambda case, skill: evaluate_student(
                    case, skill, student, policy_path=cfg.policy_path
                ),
                promote=args.promote,
                ledger_path=Path(args.ledger).expanduser() if args.ledger else None,
            )
            _emit_json({"ok": True, "result": report.to_dict()}, compact=compact, stream=sys.stdout)
            return 0

        raise PublisherError(f"Unknown command: {args.command}")
    except PublisherError as exc:
        payload: dict[str, Any] = {"ok": False, "code": exc.code, "error": str(exc)}
        if exc.details:
            payload["details"] = exc.details
        _emit_json(payload, compact=compact, stream=sys.stderr)
        return 1
    except Exception as exc:
        _emit_json({"ok": False, "code": "unexpected_error", "error": str(exc)}, compact=compact, stream=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

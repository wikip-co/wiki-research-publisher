"""Human-feedback PR revision loop (`revise-pr`)."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .config import PublisherConfig
from .errors import GitPRError
from .models import RevisionTrace
from .render import validate_rendered_markdown


def _run(cmd: list[str], *, cwd: Path | None = None, input_text: str | None = None, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        input=input_text,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def fetch_pr_review_context(repo_slug: str, pr_number: int) -> dict[str, Any]:
    """Fetch PR metadata, reviews, comments, and unified diff via `gh`."""
    gh = shutil.which("gh")
    if not gh:
        raise GitPRError("gh CLI not found on PATH")

    meta_proc = _run(
        [
            gh,
            "pr",
            "view",
            str(pr_number),
            "--repo",
            repo_slug,
            "--json",
            "number,title,body,headRefName,baseRefName,reviews,comments,files",
        ]
    )
    if meta_proc.returncode != 0:
        raise GitPRError(f"gh pr view failed: {(meta_proc.stderr or meta_proc.stdout)[:400]}")
    data = json.loads(meta_proc.stdout)

    diff_proc = _run([gh, "pr", "diff", str(pr_number), "--repo", repo_slug])
    data["diff"] = diff_proc.stdout if diff_proc.returncode == 0 else ""
    return data


def build_revision_prompt(context: dict[str, Any], *, policy_text: str = "") -> str:
    reviews = context.get("reviews") or []
    comments = context.get("comments") or []
    feedback_lines = []
    for r in reviews:
        if r.get("body"):
            feedback_lines.append(f"[Review {r.get('state', '')}]: {r['body']}")
    for c in comments:
        if c.get("body") and "<!-- pr-revise-summary -->" not in c["body"]:
            feedback_lines.append(f"[Comment]: {c['body']}")

    return (
        f"Revise PR #{context.get('number')}: {context.get('title', '')}\n\n"
        f"## Human Feedback\n" + ("\n".join(feedback_lines) or "(No review comments found)") + "\n\n"
        + (f"## Editorial Policy\n{policy_text}\n\n" if policy_text else "")
        + "## Current PR Diff\n```diff\n"
        + str(context.get("diff") or "")[:8000]
        + "\n```\n\n"
        "Apply ONLY the requested revisions cleanly to the Markdown files in this worktree."
    )


def revise_pull_request(
    repo_root: Path,
    *,
    repo_slug: str,
    pr_number: int,
    backend: str = "codex",
    config: PublisherConfig | None = None,
    publish: bool = False,
    trace_dir: Path | None = None,
) -> RevisionTrace:
    """Check out a PR head in an isolated worktree, apply human review feedback via frontier CLI, and validate."""
    cfg = config or PublisherConfig()
    root = repo_root.expanduser().resolve()
    context = fetch_pr_review_context(repo_slug, pr_number)
    head_ref = str(context.get("headRefName") or "")
    if not head_ref:
        raise GitPRError(f"Could not determine head branch for PR #{pr_number}")

    fetch = _run(["git", "fetch", "origin", head_ref], cwd=root)
    if fetch.returncode != 0:
        raise GitPRError(f"git fetch failed: {fetch.stderr}")

    policy_text = (
        cfg.policy_path.read_text(encoding="utf-8")
        if cfg.policy_path and cfg.policy_path.is_file()
        else ""
    )
    prompt = build_revision_prompt(context, policy_text=policy_text)

    binary_name = getattr(cfg, f"{backend}_bin", backend)
    binary = shutil.which(binary_name)
    if not binary and backend == "freehand" and binary_name == "freehand-local":
        binary = shutil.which("freehand")
    if not binary:
        raise GitPRError(f"Revision backend CLI not found: {binary_name!r}")

    with tempfile.TemporaryDirectory(prefix=f"pr-revise-{pr_number}-") as tmp:
        wt_path = Path(tmp) / "worktree"
        add = _run(["git", "worktree", "add", "--detach", str(wt_path), "FETCH_HEAD"], cwd=root)
        if add.returncode != 0:
            raise GitPRError(f"git worktree add failed: {add.stderr}")
        try:
            if backend == "codex":
                cmd = [binary, "exec", "-C", str(wt_path), "-"]
                proc = _run(cmd, cwd=wt_path, input_text=prompt, timeout=300)
            elif backend == "claude":
                cmd = [binary, "-p", "--output-format", "text"]
                proc = _run(cmd, cwd=wt_path, input_text=prompt, timeout=300)
            elif backend == "freehand":
                cmd = [binary]
                if cfg.freehand_effort:
                    cmd.extend(["--effort", cfg.freehand_effort])
                cmd.extend(["-p", "-"])
                proc = _run(cmd, cwd=wt_path, input_text=prompt, timeout=300)
            else:
                cmd = [binary, "-p", prompt]
                proc = _run(cmd, cwd=wt_path, timeout=300)

            if proc.returncode != 0:
                raise GitPRError(f"{backend} revision failed: {(proc.stderr or proc.stdout)[:400]}")

            status = _run(["git", "status", "--porcelain"], cwd=wt_path)
            changed = [line[3:].strip() for line in status.stdout.splitlines() if line.strip()]
            diff_out = _run(["git", "diff"], cwd=wt_path).stdout

            val_errors: list[str] = []
            for rel in changed:
                if rel.endswith(".md") and (wt_path / rel).is_file():
                    val_errors.extend(
                        validate_rendered_markdown((wt_path / rel).read_text(encoding="utf-8"))
                    )

            pushed = False
            commit_sha = ""
            if publish and changed and not val_errors:
                _run(["git", "add", "--", *changed], cwd=wt_path)
                c = _run(["git", "commit", "-m", f"Address review feedback on PR #{pr_number}"], cwd=wt_path)
                if c.returncode == 0:
                    commit_sha = _run(["git", "rev-parse", "HEAD"], cwd=wt_path).stdout.strip()
                    p = _run(["git", "push", "origin", f"HEAD:refs/heads/{head_ref}"], cwd=wt_path)
                    pushed = p.returncode == 0

            trace = RevisionTrace(
                repo_slug=repo_slug,
                pr_number=pr_number,
                backend=backend,
                changed_files=changed,
                diff_chars=len(diff_out),
                validation_errors=val_errors,
                pushed=pushed,
                commit_sha=commit_sha,
            )
            if trace_dir is not None:
                trace_dir.mkdir(parents=True, exist_ok=True)
                (trace_dir / f"pr-{pr_number}.json").write_text(
                    json.dumps(trace.to_dict(), indent=2) + "\n",
                    encoding="utf-8",
                )
            return trace
        finally:
            _run(["git", "worktree", "remove", "--force", str(wt_path)], cwd=root)

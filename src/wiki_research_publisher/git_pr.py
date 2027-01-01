"""Isolated git worktree publishing and GitHub draft-PR automation."""

from __future__ import annotations

import json
import re
import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .errors import GitPRError


def _run(cmd: list[str], *, cwd: Path, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _slugify(value: str, *, max_len: int = 48) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", (value or "").strip().lower()).strip("-")
    return cleaned[:max_len].strip("-") or "research-update"


def find_open_pr_duplicate(
    repo_root: Path,
    identifiers: list[str],
    *,
    repo_slug: str | None = None,
    target_path: str = "",
) -> dict[str, Any] | None:
    """Check open PR titles/bodies via `gh pr list` for an already-open PR citing the same DOI/URL."""
    gh = shutil.which("gh")
    needles = [i.strip().lower() for i in identifiers if i and len(i.strip()) >= 6]
    if not gh:
        raise GitPRError("Cannot check open PRs without gh")

    cmd = [gh, "pr", "list", "--state", "open", "--limit", "100", "--json", "number,title,url,body,files"]
    if repo_slug:
        cmd.extend(["--repo", repo_slug])
    proc = _run(cmd, cwd=repo_root, timeout=30)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise GitPRError("Could not check open PRs")
    try:
        prs = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise GitPRError("Invalid open PR list") from exc
    if not isinstance(prs, list) or len(prs) >= 100:
        raise GitPRError("Open PR list invalid or possibly truncated")

    for pr in prs:
        if target_path:
            files = pr.get("files")
            if not isinstance(files, list) or len(files) >= 100:
                raise GitPRError("Incomplete PR file list")
            if any(f["path"] == target_path for f in files):
                return {"number": pr["number"], "url": pr["url"], "matched": target_path}
        haystack = f"{pr.get('title', '')}\n{pr.get('body', '')}".lower()
        for needle in needles:
            if needle in haystack:
                return {"number": pr.get("number"), "url": pr.get("url"), "matched": needle}
    return None


def publish_markdown_to_draft_pr(
    repo_root: Path,
    *,
    target_rel_path: str,
    rendered_markdown: str,
    commit_message: str,
    pr_title: str,
    pr_body: str,
    base_branch: str = "main",
    branch_name: str | None = None,
    push_and_pr: bool = True,
    draft: bool = True,
    repo_slug: str | None = None,
) -> dict[str, str]:
    """Apply rendered_markdown inside an isolated git worktree, commit, and optionally open a draft PR."""
    root = repo_root.expanduser().resolve()
    branch = branch_name or f"research/{_slugify(Path(target_rel_path).stem)}-{secrets.token_hex(4)}"

    with tempfile.TemporaryDirectory(prefix="wiki-publisher-wt-") as tmp_dir:
        wt_path = Path(tmp_dir) / "worktree"
        add_proc = _run(
            ["git", "worktree", "add", "-b", branch, str(wt_path), base_branch],
            cwd=root,
        )
        if add_proc.returncode != 0:
            raise GitPRError(f"git worktree add failed: {(add_proc.stderr or add_proc.stdout)[:400]}")

        pushed = False
        succeeded = False
        try:
            dest = (wt_path / target_rel_path).resolve()
            if wt_path.resolve() not in dest.parents:
                raise GitPRError(f"Target path escapes worktree: {target_rel_path}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(rendered_markdown, encoding="utf-8")

            stage = _run(["git", "add", "--", target_rel_path], cwd=wt_path)
            if stage.returncode != 0:
                raise GitPRError(f"git add failed: {stage.stderr}")

            commit = _run(["git", "commit", "-m", commit_message], cwd=wt_path)
            if commit.returncode != 0:
                raise GitPRError(f"git commit failed: {(commit.stderr or commit.stdout)[:400]}")

            sha_proc = _run(["git", "rev-parse", "HEAD"], cwd=wt_path)
            commit_sha = sha_proc.stdout.strip()

            pr_url = ""
            if push_and_pr:
                push = _run(["git", "push", "-u", "origin", branch], cwd=wt_path)
                if push.returncode != 0:
                    raise GitPRError(f"git push failed: {(push.stderr or push.stdout)[:400]}")
                pushed = True

                gh = shutil.which("gh")
                if not gh:
                    raise GitPRError("gh CLI not found on PATH; cannot open Pull Request")
                pr_cmd = [
                    gh,
                    "pr",
                    "create",
                    "--base",
                    base_branch,
                    "--head",
                    branch,
                    "--title",
                    pr_title,
                    "--body",
                    pr_body,
                ]
                if draft:
                    pr_cmd.append("--draft")
                if repo_slug:
                    pr_cmd.extend(["--repo", repo_slug])
                pr_proc = _run(pr_cmd, cwd=wt_path)
                if pr_proc.returncode != 0:
                    raise GitPRError(f"gh pr create failed: {(pr_proc.stderr or pr_proc.stdout)[:400]}")
                pr_url = pr_proc.stdout.strip().splitlines()[-1].strip()

            succeeded = True
            return {"branch": branch, "commit_sha": commit_sha, "pr_url": pr_url}
        finally:
            _run(["git", "worktree", "remove", "--force", str(wt_path)], cwd=root)
            if pushed and not succeeded:
                _run(["git", "push", "origin", "--delete", branch], cwd=root)
            if not succeeded or not push_and_pr:
                _run(["git", "branch", "-D", branch], cwd=root)

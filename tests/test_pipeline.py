from __future__ import annotations

import subprocess
from pathlib import Path

from wiki_research_publisher.models import SourcePacket
from wiki_research_publisher.pipeline import run_draft, run_publish


class _StubLLM:
    def __init__(self, response: dict) -> None:
        self._response = response

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict:
        return self._response


def _init_git_repo(root: Path) -> Path:
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test Bot"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "bot@example.org"], cwd=root, check=True, capture_output=True)
    (root / "Natural Healing").mkdir()
    (root / "Natural Healing" / "Ginger.md").write_text(
        "---\ntitle: Ginger\ntags:\n- Digestive\n---\n\n**Ginger** is a rhizome.\n\n## Healing Properties\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial"], cwd=root, check=True, capture_output=True)
    return root


def test_run_draft_and_local_publish_in_isolated_worktree(tmp_path: Path) -> None:
    repo = _init_git_repo(tmp_path / "wiki")
    packet = SourcePacket(
        title="Ginger Reduces Postoperative Nausea in Adults",
        url="https://example.org/ginger",
        doi="10.1000/ginger.2026",
        study_type="Human Study: Randomized Controlled Trial",
        abstract="In 120 adults, ginger reduced postoperative nausea incidence by 32% compared with placebo.",
    )
    stub = _StubLLM(
        {
            "action": "update_existing",
            "target_path": "Natural Healing/Ginger.md",
            "target_entity": "Ginger",
            "study_type": "Human Study: Randomized Controlled Trial",
            "tags": ["Nausea Relief"],
            "bullets": [
                {
                    "text": "In 120 adults, ginger reduced postoperative nausea incidence by 32% compared with placebo.",
                    "source_quote": "In 120 adults, ginger reduced postoperative nausea incidence by 32% compared with placebo.",
                    "heading": "## Healing Properties",
                    "subsection": "Nausea Relief",
                    "claim_kind": "source_finding",
                    "evidence_scope": "human",
                }
            ],
        }
    )

    plan, draft = run_draft(packet, repo_root=repo, llm_client=stub, domain="Natural Healing")
    assert plan.action == "update_existing"
    assert draft.validation.valid is True
    assert draft.footnote_num == 1

    pub = run_publish(
        packet,
        repo_root=repo,
        llm_client=stub,
        domain="Natural Healing",
        push_and_pr=False,
    )
    assert pub.published is True
    assert pub.branch == "research/ginger"
    assert len(pub.commit_sha) == 40
    # Main working tree remains completely clean and untouched
    status = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, check=True)
    assert status.stdout.strip() == ""

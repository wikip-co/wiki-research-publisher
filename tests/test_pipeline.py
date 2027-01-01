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
    assert pub.published is False
    assert pub.local_commit is True
    assert pub.pr_url == ""
    assert pub.branch.startswith("research/ginger-")
    assert len(pub.commit_sha) == 40
    # Main working tree remains completely clean and no orphan branch left behind
    status = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, check=True)
    assert status.stdout.strip() == ""
    branches = subprocess.run(
        ["git", "branch", "--list", "research/*"], cwd=repo, capture_output=True, text=True, check=True
    )
    assert branches.stdout.strip() == ""


def test_precomputed_plan_skips_llm_call_for_draft_and_publish(tmp_path: Path) -> None:
    import json

    from wiki_research_publisher.cli import main as cli_main

    repo = _init_git_repo(tmp_path / "wiki")
    packet_file = tmp_path / "packet.json"
    packet_file.write_text(
        json.dumps(
            {
                "title": "Ginger Reduces Postoperative Nausea in Adults",
                "url": "https://example.org/ginger",
                "doi": "10.1000/ginger.2026",
                "study_type": "Human Study: Randomized Controlled Trial",
                "abstract": "In 120 adults, ginger reduced postoperative nausea incidence by 32% compared with placebo.",
            }
        ),
        encoding="utf-8",
    )
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(
        json.dumps(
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
        ),
        encoding="utf-8",
    )

    class _ExplodingLLM:
        def complete_json(self, system_prompt: str, user_prompt: str) -> dict:
            raise AssertionError("LLM should not be called when precomputed_plan is supplied")

    pkt = SourcePacket.from_dict(json.loads(packet_file.read_text(encoding="utf-8")))
    plan_dict = json.loads(plan_file.read_text(encoding="utf-8"))
    plan, draft = run_draft(
        pkt,
        repo_root=repo,
        llm_client=_ExplodingLLM(),
        precomputed_plan=plan_dict,
        domain="Natural Healing",
    )
    assert plan.action == "update_existing"
    assert draft.validation.valid is True
    assert draft.footnote_num == 1

    # End-to-end CLI smoke check with --plan on draft and local-only publish (no LLM needed)
    assert cli_main(["draft", "--packet", str(packet_file), "--plan", str(plan_file), "--repo", str(repo), "--domain", "Natural Healing"]) == 0
    assert cli_main(["publish", "--packet", str(packet_file), "--plan", str(plan_file), "--repo", str(repo), "--domain", "Natural Healing", "--local-only"]) == 0


def test_preexisting_empty_heading_stub_is_warning_not_error(tmp_path: Path) -> None:
    repo = _init_git_repo(tmp_path / "wiki_stubs")
    ginger = repo / "Natural Healing" / "Ginger.md"
    ginger.write_text(
        "---\ntitle: Ginger\ntags:\n- Digestive\n---\n\n"
        "**Ginger** is a rhizome.\n\n"
        "## Healing Properties\n\n"
        "### Lung Cancer\n\n"
        "### Nausea Relief\n",
        encoding="utf-8",
    )
    packet = SourcePacket(
        title="Ginger Reduces Postoperative Nausea in Adults",
        url="https://example.org/ginger",
        doi="10.1000/ginger.2026",
        study_type="Human Study: Randomized Controlled Trial",
        abstract="In 120 adults, ginger reduced postoperative nausea incidence by 32% compared with placebo.",
    )
    plan_dict = {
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

    _, draft = run_draft(
        packet,
        repo_root=repo,
        precomputed_plan=plan_dict,
        domain="Natural Healing",
    )
    assert draft.validation.valid is True
    assert draft.validation.errors == []
    assert any("preexisting_rendered:empty_heading_stub:### Lung Cancer" in w for w in draft.validation.warnings)

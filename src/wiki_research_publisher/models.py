from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class SourcePacket:
    title: str
    url: str
    doi: str = ""
    pmid: str = ""
    journal: str = ""
    pub_date: str = ""
    study_type: str = ""
    authors: list[str] = field(default_factory=list)
    institutions: list[str] = field(default_factory=list)
    abstract: str = ""
    body_markdown: str = ""
    archive_url: str = ""
    subject_scope: str = ""
    coverage: str = ""
    archive_sha256: str = ""
    keywords: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SourcePacket:
        return cls(
            title=str(data.get("title") or "").strip(),
            url=str(data.get("url") or data.get("canonical_url") or data.get("requested_url") or "").strip(),
            doi=str(data.get("doi") or "").strip(),
            pmid=str(data.get("pmid") or "").strip(),
            journal=str(data.get("journal") or "").strip(),
            pub_date=str(data.get("pub_date") or "").strip(),
            study_type=str(data.get("study_type") or "").strip(),
            authors=[str(a).strip() for a in (data.get("authors") or []) if str(a).strip()],
            institutions=[str(i).strip() for i in (data.get("institutions") or []) if str(i).strip()],
            abstract=str(data.get("abstract") or "").strip(),
            body_markdown=str(data.get("body_markdown") or data.get("body_text") or "").strip(),
            archive_url=str(data.get("archive_url") or "").strip(),
            subject_scope=str(data.get("subject_scope") or "").strip(),
            coverage=str(data.get("coverage") or "").strip(),
            archive_sha256=str(data.get("archive_sha256") or "").strip(),
            keywords=[str(k).strip() for k in (data.get("keywords") or []) if str(k).strip()],
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ClaimBullet:
    text: str
    source_quote: str
    heading: str = "## Healing Properties"
    subsection: str = ""
    claim_kind: str = "source_finding"  # source_finding | background_fact
    evidence_scope: str = "unknown"  # human | animal | in_vitro | computational | review_summary | unknown
    certainty_quote: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class DraftPlan:
    action: str  # update_existing | create_new | skip
    target_path: str
    target_entity: str
    study_type: str = ""
    tags: list[str] = field(default_factory=list)
    opening_definition: str = ""
    bullets: list[ClaimBullet] = field(default_factory=list)
    skip_reason: str = ""
    normalization_notes: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DraftPlan:
        raw_bullets = data.get("bullets") or []
        bullets: list[ClaimBullet] = []
        for item in raw_bullets:
            if not isinstance(item, dict):
                continue
            bullets.append(
                ClaimBullet(
                    text=str(item.get("text") or "").strip(),
                    source_quote=str(item.get("source_quote") or "").strip(),
                    heading=str(item.get("heading") or "## Healing Properties").strip(),
                    subsection=str(item.get("subsection") or "").strip(),
                    claim_kind=str(item.get("claim_kind") or "source_finding").strip(),
                    certainty_quote=str(item.get("certainty_quote") or "").strip(),
                    evidence_scope=str(item.get("evidence_scope") or "unknown").strip(),
                )
            )
        return cls(
            action=str(data.get("action") or "skip").strip(),
            target_path=str(data.get("target_path") or "").strip(),
            target_entity=str(data.get("target_entity") or "").strip(),
            study_type=str(data.get("study_type") or "").strip(),
            tags=[str(t).strip() for t in (data.get("tags") or []) if str(t).strip()],
            opening_definition=str(data.get("opening_definition") or "").strip(),
            bullets=bullets,
            skip_reason=str(data.get("skip_reason") or "").strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "target_path": self.target_path,
            "target_entity": self.target_entity,
            "study_type": self.study_type,
            "tags": list(self.tags),
            "opening_definition": self.opening_definition,
            "bullets": [b.to_dict() for b in self.bullets],
            "skip_reason": self.skip_reason,
            "normalization_notes": list(self.normalization_notes),
        }


@dataclass(frozen=True, slots=True)
class ValidationReport:
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class PublishResult:
    action: str
    target_path: str
    target_entity: str
    footnote_num: int
    bullet_count: int
    validation: ValidationReport
    rendered_markdown: str
    diff: str = ""
    branch: str = ""
    commit_sha: str = ""
    pr_url: str = ""
    published: bool = False
    local_commit: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "target_path": self.target_path,
            "target_entity": self.target_entity,
            "footnote_num": self.footnote_num,
            "bullet_count": self.bullet_count,
            "validation": self.validation.to_dict(),
            "diff": self.diff,
            "branch": self.branch,
            "commit_sha": self.commit_sha,
            "pr_url": self.pr_url,
            "published": self.published,
            "local_commit": self.local_commit,
        }


@dataclass(frozen=True, slots=True)
class RevisionTrace:
    repo_slug: str
    pr_number: int
    backend: str
    changed_files: list[str]
    diff_chars: int
    validation_errors: list[str]
    pushed: bool = False
    commit_sha: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DistillReport:
    proposed_rule: str
    baseline_pass_rate: float
    candidate_pass_rate: float
    promoted: bool
    reason: str
    cases_evaluated: int
    skill_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

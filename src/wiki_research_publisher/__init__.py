from __future__ import annotations

from .cli import main
from .config import PublisherConfig
from .distill import (
    append_distilled_rule,
    evaluate_regression_gate,
    propose_generalized_rule,
    run_skill_distillation,
)
from .errors import (
    ConfigurationError,
    GitPRError,
    LLMError,
    ModelBusyError,
    PlanValidationError,
    PublisherError,
    RenderError,
)
from .git_pr import find_open_pr_duplicate, publish_markdown_to_draft_pr
from .llm import (
    AgentCLIClient,
    JSONLLMClient,
    OpenAICompatibleClient,
    extract_json_object,
    salvage_truncated_draft_json,
)
from .models import (
    ClaimBullet,
    DistillReport,
    DraftPlan,
    PublishResult,
    RevisionTrace,
    SourcePacket,
    ValidationReport,
)
from .pipeline import run_draft, run_publish
from .prompts import build_bounded_source_packet, compose_draft_prompts
from .render import (
    apply_draft_plan,
    canonicalize_url,
    extract_footnote_identifiers,
    extract_packet_identifiers,
    extract_pmid,
    find_existing_footnote,
    match_existing_footnote,
    next_footnote_number,
    normalize_doi,
    normalize_subsection,
    parse_footnote_index,
    render_footnote_block,
    validate_rendered_markdown,
)
from .revise import (
    build_revision_prompt,
    fetch_pr_review_context,
    revise_pull_request,
    validate_revised_markdown_against_packet,
)
from .validate import (
    extract_entity_aliases,
    normalize_draft_plan,
    source_is_strictly_preclinical,
    split_multi_sentence_bullet,
    validate_draft_plan,
)

__all__ = [
    "AgentCLIClient",
    "ClaimBullet",
    "ConfigurationError",
    "DistillReport",
    "DraftPlan",
    "GitPRError",
    "JSONLLMClient",
    "LLMError",
    "ModelBusyError",
    "OpenAICompatibleClient",
    "PlanValidationError",
    "PublishResult",
    "PublisherConfig",
    "PublisherError",
    "RenderError",
    "RevisionTrace",
    "SourcePacket",
    "ValidationReport",
    "append_distilled_rule",
    "apply_draft_plan",
    "build_bounded_source_packet",
    "build_revision_prompt",
    "canonicalize_url",
    "compose_draft_prompts",
    "evaluate_regression_gate",
    "extract_entity_aliases",
    "extract_footnote_identifiers",
    "extract_json_object",
    "extract_packet_identifiers",
    "extract_pmid",
    "fetch_pr_review_context",
    "find_existing_footnote",
    "find_open_pr_duplicate",
    "main",
    "match_existing_footnote",
    "next_footnote_number",
    "normalize_doi",
    "normalize_draft_plan",
    "normalize_subsection",
    "parse_footnote_index",
    "propose_generalized_rule",
    "publish_markdown_to_draft_pr",
    "render_footnote_block",
    "revise_pull_request",
    "run_draft",
    "run_publish",
    "run_skill_distillation",
    "salvage_truncated_draft_json",
    "source_is_strictly_preclinical",
    "split_multi_sentence_bullet",
    "validate_draft_plan",
    "validate_rendered_markdown",
    "validate_revised_markdown_against_packet",
]

# wiki-research-publisher

[Published guide](https://wikip-co.github.io/wiki-research-publisher/) · [Component guide](lat.md/lat.md) · [Research handbook](https://wikip-co.github.io/wikip-research-project/)

[Architecture, commands, modules and behavior diagrams](docs/diagrams/README.md)

Standalone CLI and Python library for policy-driven LLM research extraction, deterministic quote/scope validation, Markdown rendering, isolated git-worktree draft-PR publishing, human-review PR revision, and regression-gated skill distillation.

## Features

- **Minimal runtime footprint**: `PyYAML` + Python 3.12 stdlib only (zero internal org dependencies).
- **Composable JSON input**: Accepts any structured source packet JSON (including direct `scholar-scraper` output) + target Markdown repo + user-owned policy/skill Markdown files ([examples/policy.md](examples/policy.md), [examples/research_skill.md](examples/research_skill.md)).
- **Resilient LLM clients**:
  - OpenAI-compatible HTTP client (llama.cpp, vLLM, Ollama, OpenAI) with optional `fcntl` single-slot lock and deterministic truncated-JSON salvage.
  - Frontier agent CLI client (`codex`, `claude`, `grok`, `agy`).
- **Deterministic normalization & validation**:
  - Verbatim `source_quote` grounding and paper-defined abbreviation alias recognition (e.g. `Green tea extract (GTE)`).
  - Preclinical/animal species scoping (`In diabetic rats, ...`) distinguished from human trials and mixed reviews.
  - Multi-sentence bullet splitting, inline citation cleanup, review meta-text filtering, generic subsection rejection, and study-type contract verification.
- **Safe Markdown rendering & PR workflow**: Preserves YAML frontmatter, inserts under matching `##`/`###` headings, reuses existing footnotes when a source is already cited, validates rendered Markdown structure, and publishes from an isolated `git worktree` via `gh pr create --draft`.
- **Feedback loop**: `revise-pr` applies human PR review comments; `distill-pr` extracts generalized editorial rules and promotes them to your skill file only if they pass the multi-case regression gate.

## Installation

```bash
uv sync
uv sync --group dev  # pytest + ruff
```

## CLI Usage

```bash
# Dry-run draft + validation + unified diff
wiki-research-publisher draft \
  --packet ./paper.json \
  --repo ./my-wiki \
  --domain "Natural Healing" \
  --policy ./examples/policy.md \
  --skill ./examples/research_skill.md

# Validate a DraftPlan JSON deterministically without calling an LLM
wiki-research-publisher validate-plan --packet ./paper.json --plan ./plan.json

# Publish to an isolated git worktree branch and open a draft PR
wiki-research-publisher publish \
  --packet ./paper.json \
  --repo ./my-wiki \
  --repo-slug org/my-wiki \
  --policy ./examples/policy.md \
  --skill ./examples/research_skill.md

# Address human review comments on an open PR
wiki-research-publisher revise-pr --repo ./my-wiki --repo-slug org/my-wiki --pr 42 --backend codex

# Distill a generalized rule from a merged PR with regression gating
wiki-research-publisher distill-pr \
  --skill ./my-skill.md \
  --initial-diff ./initial.diff \
  --merged-diff ./merged.diff \
  --cases-json ./regression-cases.json \
  --promote
```

## Tests & Benchmarks

```bash
# Offline unit tests
uv run pytest -v

# Offline validator/renderer throughput & contract benchmark
uv run python benchmarks/bench_offline.py

# Opt-in live local LLM extraction benchmark (9 cases: RCT, animal scope, negative result, prompt injection, etc.)
uv run python benchmarks/bench_llm.py --live --base-url http://127.0.0.1:8080/v1 --model qwen3-27b
```

## License

MIT

### Reviewed plans and regression tests

The controller supplies scope, coverage and an archive SHA-256 in the packet. Each bullet can carry a separate verbatim certainty_quote for a GRADE finding. Use --expected-diff-sha256 on publish to pin the UTF-8 diff from a validated draft. An open PR touching the target page or citing the same source prevents another publication. The optional RESEARCH_PUBLISH_RECEIPT file is created exclusively. A local commit has local_only set and no PR URL.

The distill-pr command now uses the local student twice per case, once per skill version. Cases contain packet, candidates and expected (action and target_path), with optional required and forbidden lists of text fragments. A prior plan can stand in for expected. Include both positive and intentional-skip cases. The teacher still defaults to Codex. Select --teacher local to keep proposal generation local too. Use --ledger for the rule, skill hashes and per-case results. Promotion requires --promote, net improvement, and no regressions.

### Archive-backed checks

For archive-backed claims, validation compares labelled effects, adjacent confidence intervals, p-value operators, heterogeneity and raw units against the selected quotation. These checks cover common formats. Inspect subgroup findings, comparator, species and the paper's own statistical inconsistencies in review. A separate archived qualifier can support a matching follow-up duration. It cannot supply an unrelated effect estimate. A subgroup null result in the opening text can trigger a review hold even when the pooled estimate is valid.

Use `draft --check-open-pr` with the usual draft arguments to check for an existing open PR for the same source or page before creating an external archive link. This is a read-only GitHub check. Publish still checks again before any Git write.

# wiki-research-publisher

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

# wiki-research-publisher

[Published guide](https://wikip-co.github.io/wiki-research-publisher/) · [Component guide](lat.md/lat.md) · [Research handbook](https://wikip-co.github.io/wikip-research-project/)

[Architecture, commands, modules and behavior diagrams](docs/diagrams/README.md)

Standalone CLI and Python library for policy-driven LLM research extraction, deterministic quote/scope validation, Markdown rendering, isolated git-worktree draft-PR publishing, locked-down human-review PR revision, and regression-gated skill distillation.

## At a Glance

| Stage | What happens | Safety stop |
| --- | --- | --- |
| **Inputs** | Verified source packet JSON, target Markdown repo, policy/skill files, optional supplied `--plan` | Never modifies the main checkout directly |
| **Plan & Validate** | Normalizes bullets, checks verbatim `source_quote` & `certainty_quote`, enforces H2 `## ` headings, normalizes `### ` subsections, verifies preclinical/cell/systematic-review scope & multi-line background quotes | Fails with explicit validation errors before rendering |
| **Render Markdown** | Inserts bullets under matching headings, tracks fenced code blocks, splits trailing footnotes, reuses footnotes by exact canonical DOI/PMID/URL matching | Zero substring collisions; refuses invalid rendered Markdown |
| **Publish / Local Commit** | Checks open PR duplicates and `--expected-diff-sha256`, writes in an isolated `git worktree`, supports `--local-only` (`published: false, local_commit: true`, cleans orphan branches on failure) | Ambiguous/duplicate PR or diff hash mismatch aborts before writing |
| **Revise & Distill** | `revise-pr` enforces single `.md` target & trusted reviewer allowlists + optional packet re-validation; `distill-pr` regression-gates rule promotion | Never promotes a rule that regresses any case |

## Key Features

- **Minimal runtime footprint**: `PyYAML` + Python 3.12 stdlib only (zero internal org dependencies).
- **Composable JSON input**: Accepts any structured source packet JSON (including `scholar-scraper` output) + target Markdown repo + user-owned policy/skill Markdown files ([examples/policy.md](examples/policy.md), [examples/research_skill.md](examples/research_skill.md)).
- **Resilient LLM clients (`llm.py`)**:
  - OpenAI-compatible HTTP client (llama.cpp, vLLM, Ollama, OpenAI) with optional `fcntl` single-slot lock and deterministic truncated-JSON salvage.
  - Frontier agent CLI client (`codex`, `claude`, `grok`, `agy`, `freehand`).
- **Deterministic normalization & validation (`validate.py`)**:
  - Verbatim `source_quote` (and optional GRADE `certainty_quote`) grounding with paper-defined abbreviation alias recognition.
  - Preclinical/animal and cell-scope verification (including preclinical systematic reviews) and multi-line background/discussion quote checks.
  - Strict H2 `## ` heading validation, subsection normalization (preventing double `### ###` prefixes), multi-sentence bullet splitting, generic subsection rejection, and archive-backed numeric/unit/CI/p-value checks.
- **Safe Markdown rendering (`render.py`)**:
  - Preserves YAML frontmatter, tracks triple-backtick/tilde code fences, and splits trailing footnote blocks cleanly.
  - Exact canonical DOI, PMID, and URL footnote matching with zero substring collisions; exports reusable helpers (`match_existing_footnote`, `parse_footnote_index`, `normalize_doi`, `normalize_subsection`, `validate_rendered_markdown`) used by `research-dashboard` composition.
- **Isolated PR & `--local-only` workflow (`pipeline.py`, `git_pr.py`)**:
  - Checks open PR duplicates (`draft --check-open-pr` and again before any Git write), pins UTF-8 diffs with `--expected-diff-sha256`, writes optional `RESEARCH_PUBLISH_RECEIPT` exclusively, and opens draft PRs from an isolated `git worktree`.
  - `--local-only` creates a local commit (`published: false`, `local_commit: true`, no PR URL) and cleans up orphan branches on failure.
- **Locked-down feedback loop (`revise.py`, `distill.py`)**:
  - `revise-pr` restricts writes to the single target `.md` file on the PR, filters review comments to `--trusted-reviewers` (or `PUBLISHER_TRUSTED_REVIEWERS` / repo owner), enforces strict git exit checks, and supports `--packet` / `--plan` re-validation via `validate_revised_markdown_against_packet`.
  - `distill-pr` evaluates each regression case with the local student before and after the candidate rule (default Codex teacher, or `--teacher local`), promoting only with `--promote`, net improvement, and zero regressions.

## Installation

```bash
uv sync
uv sync --group dev  # pytest + ruff
```

## CLI Usage

```bash
# Dry-run draft + validation + unified diff (add --check-open-pr for read-only PR check)
wiki-research-publisher draft \
  --packet ./paper.json \
  --repo ./my-wiki \
  --domain "Natural Healing" \
  --policy ./examples/policy.md \
  --skill ./examples/research_skill.md

# Validate a DraftPlan JSON deterministically without calling an LLM
wiki-research-publisher validate-plan --packet ./paper.json --plan ./plan.json

# Publish to an isolated git worktree branch and open a draft PR (add --local-only for local commit only)
wiki-research-publisher publish \
  --packet ./paper.json \
  --repo ./my-wiki \
  --repo-slug org/my-wiki \
  --policy ./examples/policy.md \
  --skill ./examples/research_skill.md

# Address trusted human review comments on an open PR with optional packet re-validation
wiki-research-publisher revise-pr \
  --repo ./my-wiki \
  --repo-slug org/my-wiki \
  --pr 42 \
  --trusted-reviewers editor-login \
  --packet ./paper.json \
  --backend codex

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
# Offline unit and audit regression tests
uv run pytest -v

# Offline validator/renderer throughput & contract benchmark
uv run python benchmarks/bench_offline.py

# Opt-in live local LLM extraction benchmark (set LOCAL_LLM_BASE_URL to loopback port 8080)
uv run python benchmarks/bench_llm.py --live --base-url "$LOCAL_LLM_BASE_URL" --model qwen3-27b
```

## License

MIT

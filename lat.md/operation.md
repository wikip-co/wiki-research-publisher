# Validate a plan and inspect its patch

Start with `validate-plan` or `draft` and inspect the packet, plan, destination, and diff together.

- **Inputs:** Source packet JSON (`archive_sha256`, scope, coverage), policy/skill files, content repo, and optional `--plan`.
- **Plan validation:** [[src/wiki_research_publisher/validate.py#validate_draft_plan]] checks verbatim `source_quote` and `certainty_quote`, strict H2 `## ` headings, normalized `### ` subsections, preclinical/animal/cell systematic-review scope, and multi-line background quotes.
- **Drafting:** [[src/wiki_research_publisher/pipeline.py#run_draft]] prepares the plan and unified diff without touching Git history; pass `--check-open-pr` for a read-only GitHub duplicate check.

## Markdown rendering and footnote matching

[[src/wiki_research_publisher/render.py#apply_draft_plan]] formats additions deterministically and re-validates the rendered page.

- **Exact footnote reuse:** [[src/wiki_research_publisher/render.py#match_existing_footnote]] matches existing footnotes by canonical DOI, PMID, or URL with zero substring collisions.
- **Structural safety:** Tracks triple-backtick and tilde code fences, splits trailing footnotes cleanly, and normalizes subsection headings via [[src/wiki_research_publisher/render.py#normalize_subsection]] so `### ###` prefixes cannot occur.
- **Shared helpers:** Exports canonical identifier, footnote-index, trailing-footnote splitting, canonical author deduplication (`"First Last"` ↔ `"Last, First"`), and rendered-Markdown checks for `research-dashboard` multi-paper composition.

## Publication boundary and local-only commits

[[src/wiki_research_publisher/pipeline.py#run_publish]] crosses the Git/GitHub write boundary and requires explicit authority.

- **Pre-write checks:** Re-runs [[src/wiki_research_publisher/git_pr.py#find_open_pr_duplicate]] and verifies `--expected-diff-sha256` against the exact UTF-8 diff.
- **`--local-only` mode:** Writes a local worktree commit returning `published: false` and `local_commit: true` with no PR URL, and cleans up orphan branches on failure.
- **Receipts:** Writes optional `RESEARCH_PUBLISH_RECEIPT` exclusively so a failed run never overwrites a prior receipt.

## Locked-down PR revision and rule distillation

[[src/wiki_research_publisher/revise.py#revise_pull_request]] and [[src/wiki_research_publisher/distill.py]] keep post-PR edits bounded.

- **Write & reviewer bounds:** `revise-pr` allows edits only to the single target `.md` file on the PR, accepts feedback only from `--trusted-reviewers` (or `PUBLISHER_TRUSTED_REVIEWERS` / repo owner), and enforces strict git command exit checks.
- **Packet re-validation:** Pass `--packet` (and optional `--plan`) to run [[src/wiki_research_publisher/revise.py#validate_revised_markdown_against_packet]] before committing revisions.
- **Rule promotion:** `distill-pr` tests the local student on every case before and after a proposed rule and promotes only with `--promote`, net gain, and zero regressions.

## Troubleshooting and verification

Check open PRs and receipts before retrying any publish command with an uncertain network outcome.

- Inspect [[src/wiki_research_publisher/git_pr.py#find_open_pr_duplicate]] to confirm whether an earlier submission already opened a PR.
- Run `uv run pytest -v` (including [[tests/test_audit_regressions.py]]) to verify footnote matching, heading validation, `--local-only` cleanup, and `revise-pr` security bounds.

See [[diagrams|the system views]] and [[lat|the component overview]].

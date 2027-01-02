# wiki-research-publisher

Validate research plans, render safe Markdown diffs, and publish or revise isolated draft pull requests.

## What it owns

Turns a verified source packet and editorial plan into a checked Markdown patch and optional draft PR without mutating the base checkout.

| Stage | Module | Safety boundary |
| --- | --- | --- |
| Validate plan | [[src/wiki_research_publisher/validate.py#validate_draft_plan]] | Verbatim quotes, H2 `## ` headings, preclinical/cell/systematic-review scope, multi-line background checks |
| Render page | [[src/wiki_research_publisher/render.py#apply_draft_plan]] | Exact canonical DOI/PMID/URL footnote reuse, fenced-code tracking, normalized `### ` subsections |
| Draft & publish | [[src/wiki_research_publisher/pipeline.py#run_publish]] | Diff SHA-256 pinning, open-PR duplicate guard, isolated worktree, `--local-only` orphan-branch cleanup |
| Revise PR | [[src/wiki_research_publisher/revise.py#revise_pull_request]] | Single `.md` allowlist, trusted reviewer allowlist, packet re-validation, strict git checks |
| Distill rules | [[src/wiki_research_publisher/distill.py]] | Before/after local student regression gate before `--promote` |

See the [system handbook](https://wikip-co.github.io/wikip-research-project/) for handoffs and [component diagrams](https://github.com/wikip-co/wiki-research-publisher/tree/main/docs/diagrams) for visual flows.

## Operating rule

Review destination, duplicate references, and the exact UTF-8 diff before authorizing publication.

- An accepted statement is only one input to page approval; schema validity never proves clinical accuracy.
- Exported rendering and matching helpers in [[src/wiki_research_publisher/render.py]] are shared directly with `research-dashboard` composition so preview and publish enforce the same rules.

## Verification

Run offline unit and regression checks before changing validation, rendering, or Git worktree logic.

- Run `uv run pytest -v` covering [[tests/test_pipeline.py]] and [[tests/test_audit_regressions.py]].
- Verify the draft PR receipt, merge commit, and deployed page independently.

## Explore

Follow a single plan from validation to draft PR or inspect the architecture diagrams.

- [[operation|Validate a plan and inspect its patch]]
- [[diagrams|Architecture and behavior]]
- [All components](https://wikip-co.github.io/wikip-research-project/repositories/)

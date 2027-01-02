# wiki-research-publisher diagrams

Visual maps of validation, rendering, isolated publication, and PR revision alongside [[operation|the operating guide]].

The [editable gallery](https://github.com/wikip-co/wiki-research-publisher/tree/main/docs/diagrams) includes the editable specs, Mermaid sources, and TLA+ proposal verification report.

## Architecture

Inputs, deterministic validation, exact footnote rendering, isolated Git worktrees, and draft PR or local-only output.

![wiki-research-publisher Architecture](../docs/diagrams/architecture.png)

## Flow and failure paths

Validation gates, rendered Markdown checks, duplicate PR stops, and `--local-only` vs draft PR exits.

![wiki-research-publisher Flow and failure paths](../docs/diagrams/flow.png)

## Module dependencies

Python package relationships across planning, validation, rendering, Git/PR publishing, revision, and distillation.

![wiki-research-publisher Module dependencies](../docs/diagrams/modules.png)

## Command entry points

CLI subcommands (`draft`, `validate-plan`, `publish`, `revise-pr`, `distill-pr`) and their outputs.

![wiki-research-publisher Command entry points](../docs/diagrams/cli.png)

## State machine

Lifecycle transitions from planned draft through validation, local commit or PR proposal, and locked-down revision.

![wiki-research-publisher State machine](../docs/diagrams/lifecycle.png)

## Checked statechart

Bounded TLA+ model checking when a proposal can open a draft pull request.

![wiki-research-publisher Checked statechart](../docs/diagrams/statechart.png)

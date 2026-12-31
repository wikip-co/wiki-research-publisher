# wiki-research-publisher diagrams

Draft generation produces a reviewable diff. Publication is a distinct operation with duplicate and validation checks.

[Source entry point](../../src/wiki_research_publisher/pipeline.py) · [Research atlas](https://agent.wikip.co/research-controller-and-repository-atlas/) · Reviewed December 31, 2026

[Architecture](#architecture) · [Flowchart](#flowchart) · [State machine](#state-machine) · [CLI architecture](#cli-architecture) · [Module map](#module-map) · [Checked statechart](#checked-statechart)

## Architecture

[![wiki-research-publisher — Components and information flow](architecture.png)](architecture.svg)

[Open SVG](architecture.svg) · [Editable source](architecture.json)

## Flowchart

[![wiki-research-publisher — Decisions in a single operation](flow.png)](flow.svg)

[Open SVG](flow.svg) · [Editable source](flow.mmd)

## State machine

[![wiki-research-publisher — Events that change the lifecycle state](lifecycle.png)](lifecycle.svg)

[Open SVG](lifecycle.svg) · [Editable source](lifecycle.mmd)

## CLI architecture

[![wiki-research-publisher — Entry points, clients and outputs](cli.png)](cli.svg)

[Open SVG](cli.svg) · [Editable source](cli.json)

## Module map

[![wiki-research-publisher — Selected dependencies and file relationships](modules.png)](modules.svg)

[Open SVG](modules.svg) · [Editable source](modules.json)

## Checked statechart

[![wiki-research-publisher — One bounded decision with explicit failure paths](statechart.png)](statechart.svg)

[Open SVG](statechart.svg) · [Editable source](statechart.mmd)

The ProposalPath model only reaches “Create draft PR” when the prerequisite (validPlan) and the final check both hold. It treats external results as inputs and omits process crashes and concurrent writers. TLC checks this abstraction. Run the code tests separately.

[TLA+ model](ProposalPath.tla) · [Config](ProposalPath.cfg) · [View](ProposalPath.mjs) · [TLC report](verification.txt)

Generated with [diagram-generator](https://github.com/anthonyrussano/diagram-generator/tree/6d75738) using spec, Mermaid and the integrated statechart runtime.

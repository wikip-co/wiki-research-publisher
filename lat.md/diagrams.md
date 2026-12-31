# wiki-research-publisher diagrams

Follow [[operation|the operating guide]] alongside these views. The [editable gallery](https://github.com/wikip-co/wiki-research-publisher/tree/main/docs/diagrams) includes the source models and verification notes.

## Architecture

Identify the inputs, local processing and external dependencies.

![wiki-research-publisher Architecture](../docs/diagrams/architecture.png)

## Flow and failure paths

Follow a successful operation and its early exits.

![wiki-research-publisher Flow and failure paths](../docs/diagrams/flow.png)

## Module dependencies

Locate the code responsible for each handoff.

![wiki-research-publisher Module dependencies](../docs/diagrams/modules.png)

## Command entry points

Match the command or control to its implementation.

![wiki-research-publisher Command entry points](../docs/diagrams/cli.png)

## State machine

Check when the operation can finish or require intervention.

![wiki-research-publisher State machine](../docs/diagrams/lifecycle.png)

## Checked statechart

Inspect the modeled transitions alongside the bounded verification report.

![wiki-research-publisher Checked statechart](../docs/diagrams/statechart.png)

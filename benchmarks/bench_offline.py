#!/usr/bin/env python3
"""Offline validator, normalizer, and Markdown renderer throughput & contract benchmark."""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

from wiki_research_publisher.models import ClaimBullet, DraftPlan, SourcePacket
from wiki_research_publisher.render import apply_draft_plan, validate_rendered_markdown
from wiki_research_publisher.validate import normalize_draft_plan, validate_draft_plan

EXISTING_ARTICLE = (
    "---\n"
    "title: Curcumin\n"
    "tags:\n"
    "- Anti-Inflammatory\n"
    "- Antioxidant\n"
    "---\n\n"
    "**Curcumin** is a polyphenol from turmeric.\n\n"
    "## Healing Properties\n\n"
    "### Anti-Inflammatory\n\n"
    "- Baseline finding.[^1]\n\n"
    "[^1]: **Title:** [Baseline](https://doi.org/10.1000/base)\n"
)


def _sample_packet() -> SourcePacket:
    return SourcePacket(
        title="Curcumin Supplementation and CRP in Metabolic Syndrome: An RCT",
        url="https://example.org/curcumin-rct",
        doi="10.1000/curc.bench",
        journal="Journal of Clinical Nutrition",
        pub_date="2026-04-01",
        study_type="Human Study: Randomized Controlled Trial",
        authors=["A. Researcher", "B. Clinician"],
        abstract=(
            "In 120 adults with metabolic syndrome, curcumin at 1000 mg/day for 12 weeks "
            "reduced serum CRP by 1.8 mg/L (p < 0.001) and lowered fasting glucose by 8.4 mg/dL."
        ),
        body_markdown=(
            "## Results\n"
            "Curcumin reduced serum CRP by 1.8 mg/L (p < 0.001) compared with placebo in 120 adults.\n"
            "Curcumin lowered fasting glucose by 8.4 mg/dL and improved HOMA-IR by 19%.\n"
        ),
    )


def _sample_plan() -> DraftPlan:
    return DraftPlan(
        action="update_existing",
        target_path="Natural Healing/Curcumin.md",
        target_entity="Curcumin",
        study_type="Human Study: Randomized Controlled Trial",
        tags=["Glycemic Control"],
        bullets=[
            ClaimBullet(
                text="Curcumin reduced serum CRP by 1.8 mg/L (p < 0.001) compared with placebo in 120 adults [14].",
                source_quote="Curcumin reduced serum CRP by 1.8 mg/L (p < 0.001) compared with placebo in 120 adults.",
                heading="## Healing Properties",
                subsection="Anti-Inflammatory",
                evidence_scope="human",
            ),
            ClaimBullet(
                text="Curcumin lowered fasting glucose by 8.4 mg/dL and improved HOMA-IR by 19%.",
                source_quote="Curcumin lowered fasting glucose by 8.4 mg/dL and improved HOMA-IR by 19%.",
                heading="## Healing Properties",
                subsection="Glycemic Control",
                evidence_scope="human",
            ),
        ],
    )


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def run_benchmark(iterations: int) -> dict[str, Any]:
    packet = _sample_packet()
    val_ms: list[float] = []
    render_ms: list[float] = []

    for _ in range(iterations):
        plan = _sample_plan()
        t0 = time.perf_counter()
        norm = normalize_draft_plan(plan, packet)
        report = validate_draft_plan(norm, packet)
        val_ms.append((time.perf_counter() - t0) * 1000.0)
        assert report.valid

        t1 = time.perf_counter()
        md, _, _ = apply_draft_plan(EXISTING_ARTICLE, norm, packet)
        r_errs = validate_rendered_markdown(md)
        render_ms.append((time.perf_counter() - t1) * 1000.0)
        assert r_errs == []

    return {
        "iterations": iterations,
        "normalize_and_validate_ms": {
            "p50": round(statistics.median(val_ms), 4),
            "p95": round(_percentile(val_ms, 95), 4),
            "ops_per_sec": round(1000.0 / statistics.median(val_ms), 1),
        },
        "render_and_verify_ms": {
            "p50": round(statistics.median(render_ms), 4),
            "p95": round(_percentile(render_ms, 95), 4),
            "ops_per_sec": round(1000.0 / statistics.median(render_ms), 1),
        },
    }


def render_markdown(r: dict[str, Any]) -> str:
    nv = r["normalize_and_validate_ms"]
    rv = r["render_and_verify_ms"]
    return (
        "# wiki-research-publisher Offline Benchmark\n\n"
        f"Iterations: **{r['iterations']}**\n\n"
        "| Stage | p50 (ms) | p95 (ms) | Throughput (ops/s) |\n"
        "| --- | ---: | ---: | ---: |\n"
        f"| Normalize + Validate DraftPlan | {nv['p50']} | {nv['p95']} | **{nv['ops_per_sec']}** |\n"
        f"| Render + Verify Markdown Diff | {rv['p50']} | {rv['p95']} | **{rv['ops_per_sec']}** |\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run offline publisher validator/renderer benchmark.")
    parser.add_argument("--iterations", type=int, default=500)
    parser.add_argument("--output-json", help="Optional JSON output path.")
    parser.add_argument("--output-md", help="Optional Markdown output path.")
    args = parser.parse_args()

    report = run_benchmark(args.iterations)
    md = render_markdown(report)
    if args.output_json:
        p = Path(args.output_json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.output_md:
        p = Path(args.output_md)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

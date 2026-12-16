"""Markdown article rendering, heading insertion, footnote deduplication, and rendered validation."""

from __future__ import annotations

import difflib
import re
from collections import defaultdict
from typing import Any

import yaml

from .models import ClaimBullet, DraftPlan, SourcePacket

_FOOTNOTE_DEF_RE = re.compile(r"^\[\^(\d+)\]:(.*)$", re.MULTILINE)
_FOOTNOTE_REF_RE = re.compile(r"\[\^(\d+)\](?!:)")
_INTERNAL_ANCHOR_LINK_RE = re.compile(r"\[[^\]]+\]\(#[^)]+\)")


def _split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    normalized = text.replace("\r\n", "\n")
    if not normalized.startswith("---\n"):
        return {}, normalized
    lines = normalized.splitlines()
    for idx, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            fm_raw = "\n".join(lines[1:idx])
            body = "\n".join(lines[idx + 1 :]).lstrip("\n")
            meta = yaml.safe_load(fm_raw) or {}
            return (meta if isinstance(meta, dict) else {}), body
    return {}, normalized


def _build_frontmatter_doc(meta: dict[str, Any], body: str) -> str:
    cleaned = {k: v for k, v in meta.items() if v not in (None, "", [])}
    if not cleaned:
        return body.strip() + "\n"
    fm = yaml.safe_dump(cleaned, sort_keys=False, allow_unicode=True, default_flow_style=False).strip()
    return f"---\n{fm}\n---\n\n{body.strip()}\n"


def find_existing_footnote(body: str, packet: SourcePacket) -> int | None:
    """Return existing footnote number if this DOI, PMID, or URL is already cited."""
    needles = [n.lower() for n in (packet.doi, packet.url) if n and len(n) >= 6]
    if not needles:
        return None
    blocks = re.split(r"(?=^\[\^\d+\]:)", body, flags=re.MULTILINE)
    for block in blocks:
        m = re.match(r"^\[\^(\d+)\]:", block)
        if not m:
            continue
        low = block.lower()
        if any(needle in low for needle in needles):
            return int(m.group(1))
    return None


def next_footnote_number(body: str) -> int:
    nums = [int(m.group(1)) for m in _FOOTNOTE_DEF_RE.finditer(body)]
    return (max(nums) + 1) if nums else 1


def render_footnote_block(fn_num: int, packet: SourcePacket, *, study_type: str = "") -> str:
    link_url = f"https://doi.org/{packet.doi}" if packet.doi else packet.url
    title_line = f"[{packet.title or 'Source'}]({link_url})" if link_url else (packet.title or "Source")
    lines = [f"[^{fn_num}]: **Title:** {title_line}<br>"]
    if packet.journal:
        lines.append(f"**Publication:** {packet.journal}<br>")
    if packet.pub_date:
        lines.append(f"**Date:** {packet.pub_date}<br>")
    effective_st = study_type or packet.study_type
    if effective_st:
        lines.append(f"**Study Type:** {effective_st}<br>")
    if packet.authors:
        lines.append(f"**Author(s):** {', '.join(packet.authors[:10])}<br>")
    if packet.institutions:
        lines.append(f"**Institution(s):** {', '.join(packet.institutions[:5])}<br>")
    if packet.coverage == "abstract":
        lines.append("**Evidence note:** These findings come from the abstract. "
                     "We could not check the full methods or results. See the linked study for details.<br>")
    elif packet.coverage == "limited":
        lines.append("**Evidence note:** This summary reports the authors’ findings. "
                     "Some outcome details could not be verified. See the linked study for context.<br>")
    archive = (packet.archive_url or "").strip()
    if archive.startswith(("https://", "http://")):
        lines.append(f"**Copy:** [archive]({archive})")
    # Remove trailing <br> from the final line
    lines[-1] = re.sub(r"<br>$", "", lines[-1])
    return "\n".join(lines)


def _insert_bullets_into_body(
    body: str,
    bullets: list[ClaimBullet],
    *,
    fn_num: int,
    include_provenance: bool = False,
) -> str:
    # Split off trailing footnotes block so new sections insert cleanly above footnotes
    fn_start = _FOOTNOTE_DEF_RE.search(body)
    if fn_start:
        main_body = body[: fn_start.start()].rstrip()
        footnotes_tail = body[fn_start.start() :].strip()
    else:
        main_body = body.rstrip()
        footnotes_tail = ""

    grouped: dict[tuple[str, str], list[ClaimBullet]] = defaultdict(list)
    for b in bullets:
        grouped[(b.heading.strip() or "## Healing Properties", b.subsection.strip())].append(b)

    lines = main_body.splitlines() if main_body else []

    for (heading, subsection), group_bullets in grouped.items():
        rendered_lines = []
        for b in group_bullets:
            prefix = ""
            if b.claim_kind == "background_fact":
                prefix = ("**Background from cited research.** The article summarizes earlier work. "
                          "The original study was not independently checked. ")
            bullet_line = f"- {prefix}{b.text}[^{fn_num}]"
            if include_provenance:
                safe_quote = b.source_quote.replace("-->", "->")[:160]
                bullet_line += f" <!-- provenance | scope={b.evidence_scope} | quote={safe_quote} -->"
            rendered_lines.append(bullet_line)

        sub_heading = f"### {subsection}" if subsection else ""
        inserted = False

        # Identically named subsections under another parent are different topics.
        for idx, line in enumerate(lines):
            if line.strip().casefold() != heading.casefold():
                continue
            end = next((i for i in range(idx+1, len(lines)) if re.match(r"^#{1,2}\s", lines[i])), len(lines))
            child = next((i for i in range(idx+1, end)
                          if sub_heading and lines[i].strip().casefold() == sub_heading.casefold()), None)
            pos = end
            if child is not None or not sub_heading:
                start = idx if child is None else child
                pos = next((i for i in range(start+1, end) if lines[i].startswith("#")), end)
            while pos > idx+1 and re.fullmatch(r"\s*(?:\[\^\d+\])?\s*", lines[pos-1]):
                pos -= 1
            block = [sub_heading, ""] if sub_heading and child is None else []
            if block or not lines[pos-1].startswith("- "):
                block.insert(0, "")
            lines[pos:pos] = [*block, *rendered_lines] + ([""] if pos < len(lines) and lines[pos].strip() else [])
            inserted = True
            break

        # 3. Else append new parent heading (and subsection) at end of main body
        if not inserted:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(heading)
            lines.append("")
            if sub_heading:
                lines.append(sub_heading)
                lines.append("")
            lines.extend(rendered_lines)

    rebuilt = "\n".join(lines).strip()
    if footnotes_tail:
        return f"{rebuilt}\n\n{footnotes_tail}"
    return rebuilt


def apply_draft_plan(
    existing_markdown: str | None,
    plan: DraftPlan,
    packet: SourcePacket,
    *,
    include_provenance: bool = False,
) -> tuple[str, int, str]:
    """Apply a DraftPlan to existing (or new) Markdown, returning (rendered_md, fn_num, unified_diff)."""
    before = existing_markdown or ""
    if existing_markdown:
        meta, body = _split_frontmatter(existing_markdown)
        existing_tags = meta.get("tags") if isinstance(meta.get("tags"), list) else []
        existing_lower = {str(t).lower() for t in existing_tags}
        for tag in plan.tags:
            if tag.lower() not in existing_lower:
                existing_tags.append(tag)
                existing_lower.add(tag.lower())
        if existing_tags:
            meta["tags"] = existing_tags
    else:
        meta = {
            "title": plan.target_entity,
            "tags": plan.tags or ["Research"],
        }
        opening = plan.opening_definition or f"**{plan.target_entity}** is a researched compound or intervention."
        body = f"{opening}\n"

    existing_fn = find_existing_footnote(body, packet)
    fn_num = existing_fn if existing_fn is not None else next_footnote_number(body)

    updated_body = _insert_bullets_into_body(
        body,
        plan.bullets,
        fn_num=fn_num,
        include_provenance=include_provenance,
    )

    if existing_fn is None:
        fn_block = render_footnote_block(fn_num, packet, study_type=plan.study_type)
        updated_body = f"{updated_body.rstrip()}\n\n{fn_block}\n"

    rendered = _build_frontmatter_doc(meta, updated_body)
    # difflib returns unterminated lines verbatim. Keep the deletion and
    # addition separate and emit the standard marker expected by git apply.
    diff = "".join(
        line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
        for line in difflib.unified_diff(
            before.splitlines(keepends=True),
            rendered.splitlines(keepends=True),
            fromfile=f"a/{plan.target_path}",
            tofile=f"b/{plan.target_path}",
        )
    )
    return rendered, fn_num, diff


def validate_rendered_markdown(markdown: str) -> list[str]:
    """Verify structural integrity of rendered Markdown (frontmatter, footnotes, anchors, empty stubs)."""
    errors: list[str] = []
    meta, body = _split_frontmatter(markdown)
    if not isinstance(meta.get("title"), str) or not str(meta.get("title")).strip():
        errors.append("rendered:missing_title")
    if "tags" in meta and not isinstance(meta["tags"], list):
        errors.append("rendered:tags_not_list")

    if _INTERNAL_ANCHOR_LINK_RE.search(body):
        errors.append("rendered:internal_anchor_link_detected")

    defined = {m.group(1) for m in _FOOTNOTE_DEF_RE.finditer(body)}
    referenced = {m.group(1) for m in _FOOTNOTE_REF_RE.finditer(body)}
    missing = sorted(referenced - defined)
    if missing:
        errors.append(f"rendered:undefined_footnotes:{','.join(missing)}")

    # Detect empty heading stubs (a heading immediately followed by another heading of same/higher level or EOF)
    # A trailing bibliography cannot fill a previously empty section.
    main = _FOOTNOTE_DEF_RE.split(body, maxsplit=1)[0]
    lines = [line.strip() for line in main.splitlines() if line.strip()]
    for idx, line in enumerate(lines):
        m = re.match(r"^(#{2,4})\s+", line)
        if not m:
            continue
        level = len(m.group(1))
        if idx + 1 >= len(lines):
            errors.append(f"rendered:empty_heading_stub:{line}")
        else:
            nxt = re.match(r"^(#{2,4})\s+", lines[idx + 1])
            if nxt and len(nxt.group(1)) <= level:
                errors.append(f"rendered:empty_heading_stub:{line}")

    return errors

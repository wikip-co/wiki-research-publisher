"""Markdown article rendering, heading insertion, footnote deduplication, and rendered validation."""

from __future__ import annotations

import difflib
import re
from collections import defaultdict
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

import yaml

from .errors import RenderError
from .models import ClaimBullet, DraftPlan, SourcePacket

_FOOTNOTE_DEF_RE = re.compile(r"^\[\^(\d+)\]:(.*)$", re.MULTILINE)
_FOOTNOTE_DEF_LINE_RE = re.compile(r"^\[\^(\d+)\]:(.*)$")
_FOOTNOTE_REF_RE = re.compile(r"\[\^(\d+)\](?!:)")
_INTERNAL_ANCHOR_LINK_RE = re.compile(r"\[[^\]]+\]\(#[^)]+\)")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_MALFORMED_HEADING_RE = re.compile(r"^#{1,6}\s+#")

_DOI_RE = re.compile(r"(?<![A-Za-z0-9])(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)")
_DOI_TRAILING_SUFFIX_RE = re.compile(
    r"(?:/tables/\d+|/figures/\d+|/(?:full|abstract|pdf|epdf|html)|\.(?:pdf|full))$",
    re.IGNORECASE,
)
_PMID_URL_RE = re.compile(
    r"(?:pubmed\.ncbi\.nlm\.nih\.gov|ncbi\.nlm\.nih\.gov/pubmed)/(\d{5,9})(?:[/?#]|$)",
    re.IGNORECASE,
)
_BARE_PMID_RE = re.compile(r"\bPMID(?:\s*[:#]\s*|\s+)(\d{5,9})\b", re.IGNORECASE)
_MD_LINK_START_RE = re.compile(r"\[([^\]]*)\]\(")
_BARE_URL_RE = re.compile(r"https?://[^\s<>\"']+")
_TRACKING_PARAMS = frozenset({"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "via"})


def _strip_trailing_balanced(token: str, *, trailing_chars: str = ".,;:/]}") -> str:
    value = token
    while value:
        if value[-1] in trailing_chars or (
            value[-1] == ")" and value.count(")") > value.count("(")
        ):
            value = value[:-1]
        else:
            break
    return value


def normalize_doi(raw: str | None) -> str:
    """Return canonical DOI stripped of resolver prefixes, publisher suffixes, and trailing punctuation."""
    if not raw:
        return ""
    cleaned = unquote(raw.strip())
    cleaned = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^doi:\s*", "", cleaned, flags=re.IGNORECASE)
    if re.match(r"^https?://academic\.oup\.com/", cleaned, re.IGNORECASE):
        path = urlsplit(cleaned).path
        oup = re.search(
            r"/(?:advance-)?article(?:-abstract|-pdf)?/doi/(10\.1093/[^/]+/[^/]+)/[0-9]+(?:/[^/]+\.pdf)?/?$",
            path,
            re.IGNORECASE,
        )
        if oup:
            cleaned = oup.group(1)
    match = _DOI_RE.search(cleaned)
    if not match:
        return ""
    doi = _strip_trailing_balanced(match.group(1))
    while True:
        stripped = _DOI_TRAILING_SUFFIX_RE.sub("", doi)
        stripped = _strip_trailing_balanced(stripped)
        if stripped == doi:
            break
        doi = stripped
    return doi


def extract_pmid(raw: str | None) -> str:
    """Extract a canonical numeric PMID from a bare ID, PubMed URL, or PMID: token."""
    if not raw:
        return ""
    text = raw.strip()
    if text.isdigit() and 5 <= len(text) <= 9:
        return text
    match = _PMID_URL_RE.search(text)
    if match:
        return match.group(1)
    bare = _BARE_PMID_RE.search(text)
    return bare.group(1) if bare else ""


def canonicalize_url(url: str | None) -> str:
    """Canonicalize an HTTP(S) URL by normalizing host, path, and stripping tracking parameters."""
    raw = (url or "").strip()
    if not raw.startswith(("http://", "https://")):
        return ""
    parsed = urlsplit(raw)
    if not parsed.hostname:
        return ""
    host = parsed.hostname.lower().removeprefix("www.")
    path = re.sub(r"/{2,}", "/", parsed.path or "/").rstrip("/") or "/"
    kept = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS and not k.lower().startswith("utm_")
    ]
    kept.sort()
    return urlunsplit(("https", host, path, urlencode(kept), ""))


def _extract_markdown_links(line: str) -> tuple[list[tuple[str, str]], str]:
    links: list[tuple[str, str]] = []
    out_chunks: list[str] = []
    cursor = 0
    length = len(line)

    while cursor < length:
        match = _MD_LINK_START_RE.search(line, cursor)
        if not match:
            out_chunks.append(line[cursor:])
            break

        title = match.group(1)
        url_start = match.end()
        pos = url_start

        if pos < length and line[pos] == "<":
            close_angle = line.find(">", pos + 1)
            if close_angle != -1 and close_angle + 1 < length and line[close_angle + 1] == ")":
                candidate = line[pos + 1 : close_angle].strip()
                if candidate.lower().startswith(("http://", "https://")):
                    links.append((title, candidate))
                    out_chunks.append(line[cursor : match.start()])
                    out_chunks.append(" ")
                    cursor = close_angle + 2
                    continue

        if not line[pos:].lower().startswith(("http://", "https://")):
            out_chunks.append(line[cursor : match.end()])
            cursor = match.end()
            continue

        depth = 1
        while pos < length and depth > 0:
            ch = line[pos]
            if ch in " \t\r\n<>":
                break
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            pos += 1

        if depth == 0:
            links.append((title, line[url_start:pos]))
            out_chunks.append(line[cursor : match.start()])
            out_chunks.append(" ")
            cursor = pos + 1
        else:
            out_chunks.append(line[cursor : match.end()])
            cursor = match.end()

    return links, "".join(out_chunks)


def _extract_bare_urls(text: str) -> tuple[list[str], str]:
    urls: list[str] = []
    out_chunks: list[str] = []
    cursor = 0
    for match in _BARE_URL_RE.finditer(text):
        cleaned = _strip_trailing_balanced(match.group(0), trailing_chars=".,;:]}")
        urls.append(cleaned)
        out_chunks.append(text[cursor : match.start()])
        out_chunks.append(" ")
        cursor = match.start() + len(cleaned)
    out_chunks.append(text[cursor:])
    return urls, "".join(out_chunks)


def normalize_subsection(subsection: str) -> str:
    """Strip any leading Markdown heading hashes and whitespace from a subsection title."""
    return re.sub(r"^#+\s*", "", (subsection or "").strip()).strip()


def _fence_mask(lines: list[str]) -> list[bool]:
    """Return a boolean mask indicating which lines are part of a fenced code block."""
    mask: list[bool] = []
    fence_char = ""
    fence_len = 0
    for line in lines:
        m = _FENCE_RE.match(line)
        if m:
            marker = m.group(1)
            if not fence_char:
                fence_char = marker[0]
                fence_len = len(marker)
                mask.append(True)
                continue
            if marker[0] == fence_char and len(marker) >= fence_len and line.strip() == marker:
                fence_char = ""
                fence_len = 0
                mask.append(True)
                continue
        mask.append(bool(fence_char))
    return mask


def _footnote_def_spans(lines: list[str], in_fence: list[bool]) -> list[tuple[int, int, int]]:
    """Return (fn_num, start_idx, end_idx_exclusive) for every footnote definition block."""
    spans: list[tuple[int, int, int]] = []
    n = len(lines)
    i = 0
    while i < n:
        if in_fence[i]:
            i += 1
            continue
        m = _FOOTNOTE_DEF_LINE_RE.match(lines[i])
        if not m:
            i += 1
            continue
        fn_num = int(m.group(1))
        start = i
        i += 1
        while i < n:
            if in_fence[i]:
                break
            line = lines[i]
            if _FOOTNOTE_DEF_LINE_RE.match(line):
                break
            if re.match(r"^#{1,6}\s", line):
                break
            if not line.strip():
                # Standard Markdown multi-paragraph footnote continuation requires >=4 leading spaces
                nxt = i + 1
                while nxt < n and not lines[nxt].strip():
                    nxt += 1
                if nxt < n and not in_fence[nxt] and lines[nxt].startswith(("    ", "\t")):
                    i = nxt
                    continue
                break
            i += 1
        spans.append((fn_num, start, i))
    return spans


def _split_trailing_footnotes(body: str) -> tuple[str, str]:
    """Split off ONLY a trailing footnote definition block at the end of the document."""
    lines = body.splitlines()
    if not lines:
        return "", ""
    in_fence = _fence_mask(lines)
    spans = _footnote_def_spans(lines, in_fence)
    if not spans:
        return body.rstrip(), ""

    last_nonblank = len(lines) - 1
    while last_nonblank >= 0 and not lines[last_nonblank].strip():
        last_nonblank -= 1
    if last_nonblank < 0:
        return "", ""

    # Walk backward across contiguous trailing footnote blocks (separated only by blank lines)
    tail_start: int | None = None
    cursor = last_nonblank
    for _, start, end in reversed(spans):
        if end - 1 < cursor:
            break
        if start <= cursor < end:
            tail_start = start
            cursor = start - 1
            while cursor >= 0 and not lines[cursor].strip():
                cursor -= 1

    if tail_start is None:
        return body.rstrip(), ""

    main_body = "\n".join(lines[:tail_start]).rstrip()
    footnotes_tail = "\n".join(lines[tail_start:]).strip()
    return main_body, footnotes_tail


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str, str | None]:
    normalized = text.lstrip("\ufeff").replace("\r\n", "\n")
    lines = normalized.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, normalized, None
    for idx, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            fm_raw = "\n".join(lines[1:idx])
            body = "\n".join(lines[idx + 1 :]).lstrip("\n")
            try:
                meta = yaml.safe_load(fm_raw)
            except yaml.YAMLError as exc:
                detail = getattr(exc, "problem", None) or str(exc).splitlines()[0]
                return {}, body, f"invalid_yaml:{detail}"
            if meta is None:
                return {}, body, None
            if not isinstance(meta, dict):
                return {}, body, "frontmatter_not_mapping"
            return meta, body, None
    return {}, normalized, "unclosed_frontmatter"


def _split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    meta, body, _ = _parse_frontmatter(text)
    return meta, body


def _build_frontmatter_doc(meta: dict[str, Any], body: str) -> str:
    cleaned = {k: v for k, v in meta.items() if v not in (None, "", [])}
    if not cleaned:
        return body.strip() + "\n"
    fm = yaml.safe_dump(cleaned, sort_keys=False, allow_unicode=True, default_flow_style=False).strip()
    return f"---\n{fm}\n---\n\n{body.strip()}\n"


def extract_footnote_identifiers(block: str) -> dict[str, set[str]]:
    """Extract exact normalized DOIs, PMIDs, and canonical URLs from a footnote definition block."""
    dois: set[str] = set()
    pmids: set[str] = set()
    urls: set[str] = set()

    for line in block.splitlines():
        md_links, stripped_md = _extract_markdown_links(line)
        for _, raw_url in md_links:
            url = _strip_trailing_balanced(raw_url, trailing_chars=".,;:]}")
            if canon := canonicalize_url(url):
                urls.add(canon)
            if doi := normalize_doi(url):
                dois.add(doi.lower())
            if pmid := extract_pmid(url):
                pmids.add(pmid)

        bare_urls, non_url_text = _extract_bare_urls(stripped_md)
        for url in bare_urls:
            if canon := canonicalize_url(url):
                urls.add(canon)
            if doi := normalize_doi(url):
                dois.add(doi.lower())
            if pmid := extract_pmid(url):
                pmids.add(pmid)

        for m in _DOI_RE.finditer(non_url_text):
            if doi := normalize_doi(m.group(1)):
                dois.add(doi.lower())

        for m in _BARE_PMID_RE.finditer(non_url_text):
            pmids.add(m.group(1))

    return {"dois": dois, "pmids": pmids, "urls": urls}


def extract_packet_identifiers(packet: SourcePacket) -> dict[str, set[str]]:
    """Extract exact normalized DOIs, PMIDs, and canonical URLs from a SourcePacket."""
    dois: set[str] = set()
    pmids: set[str] = set()
    urls: set[str] = set()

    for candidate in (packet.doi, packet.url):
        if doi := normalize_doi(candidate):
            dois.add(doi.lower())

    for candidate in (packet.pmid, packet.url):
        if pmid := extract_pmid(candidate):
            pmids.add(pmid)

    if canon := canonicalize_url(packet.url):
        urls.add(canon)
    for doi in dois:
        if doi_url := canonicalize_url(f"https://doi.org/{doi}"):
            urls.add(doi_url)

    return {"dois": dois, "pmids": pmids, "urls": urls}


def parse_footnote_index(body: str) -> dict[int, dict[str, set[str]]]:
    """Parse all footnote definitions in a Markdown body into a reusable identifier index."""
    lines = body.splitlines()
    in_fence = _fence_mask(lines)
    index: dict[int, dict[str, set[str]]] = {}
    for fn_num, start, end in _footnote_def_spans(lines, in_fence):
        block = "\n".join(lines[start:end])
        index[fn_num] = extract_footnote_identifiers(block)
    return index


def match_existing_footnote(
    footnote_index: dict[int, dict[str, set[str]]],
    packet: SourcePacket,
) -> int | None:
    """Match a SourcePacket against a pre-parsed footnote index by exact DOI, PMID, or URL token."""
    pkt_ids = extract_packet_identifiers(packet)
    if not (pkt_ids["dois"] or pkt_ids["pmids"] or pkt_ids["urls"]):
        return None
    for fn_num, fn_ids in footnote_index.items():
        if (
            (pkt_ids["dois"] and (pkt_ids["dois"] & fn_ids["dois"]))
            or (pkt_ids["pmids"] and (pkt_ids["pmids"] & fn_ids["pmids"]))
            or (pkt_ids["urls"] and (pkt_ids["urls"] & fn_ids["urls"]))
        ):
            return fn_num
    return None


def find_existing_footnote(body: str, packet: SourcePacket) -> int | None:
    """Return existing footnote number if this DOI, PMID, or canonical URL is already cited."""
    return match_existing_footnote(parse_footnote_index(body), packet)


def next_footnote_number(body: str) -> int:
    lines = body.splitlines()
    in_fence = _fence_mask(lines)
    nums = [fn_num for fn_num, _, _ in _footnote_def_spans(lines, in_fence)]
    return (max(nums) + 1) if nums else 1


def _author_dedupe_key(name: str) -> str:
    """Canonicalize 'Last, First' and 'First Last' variants to one lowercase key."""
    cleaned = " ".join(name.split()).strip(" ;,")
    if "," in cleaned:
        parts = [p.strip() for p in cleaned.split(",", 1)]
        if parts[0] and parts[1]:
            cleaned = f"{parts[1]} {parts[0]}"
    tokens = [t.strip(".") for t in cleaned.casefold().split() if t.strip(".")]
    return " ".join(tokens)


def dedupe_authors(authors: list[str]) -> list[str]:
    """Deduplicate author strings across 'First Last' and 'Last, First' forms."""
    seen: set[str] = set()
    out: list[str] = []
    for raw in authors:
        cleaned = " ".join(str(raw).split()).strip(" ;,")
        if not cleaned:
            continue
        key = _author_dedupe_key(cleaned)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(cleaned)
    return out


def render_footnote_block(fn_num: int, packet: SourcePacket, *, study_type: str = "") -> str:
    norm_doi = normalize_doi(packet.doi)
    link_url = f"https://doi.org/{norm_doi}" if norm_doi else packet.url
    title_line = f"[{packet.title or 'Source'}]({link_url})" if link_url else (packet.title or "Source")
    lines = [f"[^{fn_num}]: **Title:** {title_line}<br>"]
    if packet.journal:
        lines.append(f"**Publication:** {packet.journal}<br>")
    if packet.pub_date:
        lines.append(f"**Date:** {packet.pub_date}<br>")
    effective_st = study_type or packet.study_type
    if effective_st:
        lines.append(f"**Study Type:** {effective_st}<br>")
    unique_authors = dedupe_authors(packet.authors)
    if unique_authors:
        lines.append(f"**Author(s):** {', '.join(unique_authors[:10])}<br>")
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


def split_trailing_footnotes(body: str) -> tuple[str, str]:
    """Public wrapper splitting only the trailing footnote block at document end."""
    return _split_trailing_footnotes(body)


def _insert_bullets_into_body(
    body: str,
    bullets: list[ClaimBullet],
    *,
    fn_num: int,
    include_provenance: bool = False,
) -> str:
    # Split off ONLY trailing footnotes so mid-document footnotes never trap subsequent headings
    main_body, footnotes_tail = _split_trailing_footnotes(body)

    grouped: dict[tuple[str, str], list[ClaimBullet]] = defaultdict(list)
    for b in bullets:
        grouped[(b.heading.strip() or "## Healing Properties", normalize_subsection(b.subsection))].append(b)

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
        in_fence = _fence_mask(lines)

        # Identically named subsections under another parent are different topics.
        for idx, line in enumerate(lines):
            if in_fence[idx] or line.strip().casefold() != heading.casefold():
                continue
            end = next(
                (i for i in range(idx + 1, len(lines)) if not in_fence[i] and re.match(r"^#{1,2}\s", lines[i])),
                len(lines),
            )
            child = next(
                (
                    i
                    for i in range(idx + 1, end)
                    if not in_fence[i] and sub_heading and lines[i].strip().casefold() == sub_heading.casefold()
                ),
                None,
            )
            pos = end
            if child is not None or not sub_heading:
                start = idx if child is None else child
                pos = next(
                    (i for i in range(start + 1, end) if not in_fence[i] and lines[i].startswith("#")),
                    end,
                )
            while pos > idx + 1 and not in_fence[pos - 1] and re.fullmatch(r"\s*(?:\[\^\d+\])?\s*", lines[pos - 1]):
                pos -= 1
            block = [sub_heading, ""] if sub_heading and child is None else []
            if block or not lines[pos - 1].startswith("- "):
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
        meta, body, fm_error = _parse_frontmatter(existing_markdown)
        if fm_error:
            raise RenderError(f"Invalid existing frontmatter: {fm_error}")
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
    """Verify structural integrity of rendered Markdown (frontmatter, footnotes, headings, anchors, empty stubs)."""
    errors: list[str] = []
    meta, body, fm_error = _parse_frontmatter(markdown)
    if fm_error:
        errors.append(f"rendered:invalid_frontmatter:{fm_error}")
    else:
        if not isinstance(meta.get("title"), str) or not str(meta.get("title")).strip():
            errors.append("rendered:missing_title")
        if "tags" in meta and not isinstance(meta["tags"], list):
            errors.append("rendered:tags_not_list")

    raw_lines = body.splitlines()
    in_fence = _fence_mask(raw_lines)
    prose_lines = [line for line, fenced in zip(raw_lines, in_fence, strict=True) if not fenced]
    prose = "\n".join(prose_lines)

    if _INTERNAL_ANCHOR_LINK_RE.search(prose):
        errors.append("rendered:internal_anchor_link_detected")

    fn_spans = _footnote_def_spans(raw_lines, in_fence)
    defined = {str(fn_num) for fn_num, _, _ in fn_spans}
    referenced = {m.group(1) for m in _FOOTNOTE_REF_RE.finditer(prose)}
    missing = sorted(referenced - defined)
    if missing:
        errors.append(f"rendered:undefined_footnotes:{','.join(missing)}")

    # Mark footnote-definition lines so footnotes never hide headings or fill empty headings
    fn_line_indices: set[int] = set()
    for _, start, end in fn_spans:
        fn_line_indices.update(range(start, end))

    # Build content items outside footnote definitions; code blocks count as real section content
    items: list[tuple[str, int | None]] = []
    for idx, line in enumerate(raw_lines):
        if idx in fn_line_indices:
            continue
        stripped = line.strip()
        if not stripped:
            continue
        if in_fence[idx]:
            items.append((stripped, None))
            continue
        if _MALFORMED_HEADING_RE.match(stripped):
            errors.append(f"rendered:malformed_heading:{stripped}")
        m = re.match(r"^(#{2,4})\s+", stripped)
        items.append((stripped, len(m.group(1)) if m else None))

    # Detect empty heading stubs (heading immediately followed by same/higher heading or EOF)
    for idx, (text, level) in enumerate(items):
        if level is None:
            continue
        if idx + 1 >= len(items):
            errors.append(f"rendered:empty_heading_stub:{text}")
        else:
            next_level = items[idx + 1][1]
            if next_level is not None and next_level <= level:
                errors.append(f"rendered:empty_heading_stub:{text}")

    return errors

"""Deterministic plan normalization and grounded evidence validation."""

from __future__ import annotations

import re

from .models import ClaimBullet, DraftPlan, SourcePacket, ValidationReport

GENERIC_SUBSECTIONS: frozenset[str] = frozenset(
    {
        "preclinical evidence",
        "clinical evidence",
        "results",
        "study findings",
        "findings",
        "overview",
        "summary",
        "evidence",
        "general",
    }
)

_META_TEXT_RE = re.compile(
    r"\b(?:this\s+review\s+(?:discusses|summarizes|examines|explores|highlights|provides)|"
    r"presented\s+in\s+this\s+review|being\s+summarized\s+in|provides\s+new\s+opportunities\s+for|"
    r"the\s+aim\s+of\s+this\s+study\s+was|this\s+study\s+aimed\s+to|"
    r"funnel\s+plot|prisma\s+guidelines|sensitivity\s+analysis\s+confirmed)\b",
    re.IGNORECASE,
)

_ANIMAL_CUE_RE = re.compile(
    r"\b(?:mice|mouse|murine|rats?|rodents?|wistar|sprague[\-\s]?dawley|c57bl/6|balb/c|"
    r"zebrafish|rabbits?|hamsters?|porcine|pigs?|canine|hens?|chickens?|broilers?|poultry|"
    r"animal\s+(?:\w+\s+)?models?|(?:in|of)\s+(?:\d+\s+)?(?:preclinical\s+)?animal\s+studies?|in\s+(?:\w+\s+)?animals|in\s+vivo)\b",
    re.IGNORECASE,
)

_HUMAN_CUE_RE = re.compile(
    r"\b(?:patients?|participants?|adults?|volunteers?|human\s+subjects?|randomized\s+controlled\s+trial|clinical\s+trial)\b",
    re.IGNORECASE,
)

_CELL_CUE_RE = re.compile(r"\b(?:in vitro|cells?|cellular|cell[- ]lines?|cultures?)\b", re.I)
_EXPERIMENTAL_CELL_RE = re.compile(
    r"\b(?:in vitro|cultured cells?|cell[- ]lines?|cell cultures?|isolated cells?|cell[- ]based assays?)\b", re.I
)
_CLINICAL_CUE_RE = re.compile(
    r"\b(?:in humans?|human (?:studies|trials)|men|women|children|infants?|neonates?|newborns?|people)\b", re.I
)
_EDITORIAL_PAGE_RE = re.compile(
    r"\b(?:(?:this|the|that|our|wiki|article|encyclopedia|entry|target)\s+page|"
    r"page\s+(?:entity|topic|subject|title|article|entry|\d+))\b",
    re.IGNORECASE,
)
_HEADING_H2_RE = re.compile(r"^## (?!#)\S")


def _normalize_subsection(raw: str) -> str:
    return re.sub(r"^#+\s*", "", (raw or "").strip()).strip()


def _background_scope_changed(quote: str, text: str) -> bool:
    """Only the quoted prior work establishes the scope of a secondary statement."""
    def human(value: str) -> bool:
        return bool(_HUMAN_CUE_RE.search(value) or _CLINICAL_CUE_RE.search(value))

    if human(text) != human(quote):
        return True
    if bool(_ANIMAL_CUE_RE.search(quote)) != bool(_ANIMAL_CUE_RE.search(text)):
        return True
    for species in (r"mice|mouse|murine", r"rats?|wistar",r"rabbits?",r"zebrafish",r"pigs?|porcine"):
        pattern = rf"\b(?:{species})\b"
        if bool(re.search(pattern, quote, re.I)) != bool(re.search(pattern, text, re.I)):
            return True
    if bool(_EXPERIMENTAL_CELL_RE.search(quote)) != bool(_EXPERIMENTAL_CELL_RE.search(text)):
        return True
    return bool(_CELL_CUE_RE.search(quote) and not _CELL_CUE_RE.search(text))


_INLINE_CITE_RE = re.compile(
    r"\s*(?:\[\d+(?:\s*[-–,]\s*\d+)*\]|\(\s*[A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*\d{4}[a-z]?(?:\s*;\s*[^)]+)?\))"
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


def _norm_ws(text: str) -> str:
    return " ".join((text or "").split()).strip()


def _expand_ligatures(text: str) -> str:
    # PDF extraction can preserve typographic ligatures. Never fold exponents or signs.
    return text.translate(str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"}))


def _norm_for_quote(text: str) -> str:
    cleaned = re.sub(r"[\u2018\u2019]", "'", _expand_ligatures(text or ""))
    cleaned = re.sub(r"[\u201c\u201d]", '"', cleaned)
    cleaned = re.sub(r"[\u2013\u2014]", "-", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def extract_entity_aliases(target_entity: str, source_text: str) -> set[str]:
    """Return lowercase entity names plus any paper-defined abbreviations like 'Green tea extract (GTE)'."""
    entity = (target_entity or "").strip()
    if not entity:
        return set()
    aliases: set[str] = {entity.lower()}
    # Hyphens in a wiki title can separate words. Require the spaced form in the source.
    spaced = entity.replace("-", " ")
    if spaced != entity and re.search(rf"(?<!\w){re.escape(spaced)}(?!\w)", source_text, re.I):
        aliases.add(spaced.lower())
    if len(entity) >= 5 and re.search(rf"\bnano{re.escape(entity)}\b", source_text, re.I):
        aliases.add("nano" + entity.lower())
    if entity.casefold() == "bee propolis" and re.search(r"\bpropolis\b", source_text, re.I):
        aliases.add("propolis")
    # Include attested singulars for plural entity titles (e.g. fatty acids).
    if entity.lower().endswith("s") and re.search(rf"\b{re.escape(entity[:-1])}\b", source_text, re.I):
        aliases.add(entity[:-1].lower())
    # Allow attested base term when entity includes a trailing category suffix (e.g. "Omega-3 Fatty Acids" -> "omega-3").
    if entity.lower().endswith(" fatty acids"):
        base_term = entity[: -len(" fatty acids")].strip()
        if len(base_term) >= 4 and re.search(rf"(?<!\w){re.escape(base_term)}(?!\w)", source_text, re.I):
            aliases.add(base_term.lower())
    # Match explicit parenthetical definition using both hyphenated and spaced entity forms:
    # e.g., "Coenzyme-Q10" matching "Coenzyme Q10 (CoQ10)" in source text.
    for form in dict.fromkeys((entity, spaced)):
        escaped = re.escape(form)
        for m in re.finditer(rf"{escaped}(?:\s+\w+){{0,2}}\s*\(([A-Z][A-Za-z0-9\-]{{1,12}})\)", source_text or "", re.IGNORECASE):
            aliases.add(m.group(1).lower())
    # Also allow derived initials if explicitly defined in parentheses in the paper (e.g. "green tea extract (GTE)")
    words = [w for w in re.findall(r"[A-Za-z]+", entity) if len(w) > 1]
    if len(words) >= 2:
        initials = "".join(w[0].upper() for w in words)
        if re.search(rf"\({re.escape(initials)}\)", source_text or ""):
            aliases.add(initials.lower())
    return aliases


def _preclinical_kind(packet: SourcePacket) -> str:
    """Return 'animal', 'in_vitro', 'preclinical', or '' for human/mixed/unspecified sources."""
    st = (packet.study_type or "").lower()
    scope = (packet.subject_scope or "").strip().lower()
    if scope in {"animal", "animal_only"}:
        return "animal"
    if scope in {"cell", "in_vitro"}:
        return "in_vitro"
    if scope == "preclinical":
        return "preclinical"
    if scope in {"human", "clinical", "mixed"}:
        return ""
    if "human" in st:
        return ""
    if "randomized" in st and not re.search(r"\b(?:animal|mice|mouse|rats?|preclinical)\b", st):
        return ""

    head = f"{packet.title}\n{packet.abstract}"
    has_human = bool(_HUMAN_CUE_RE.search(head) or _CLINICAL_CUE_RE.search(head))
    if has_human:
        return ""
    has_animal = bool(_ANIMAL_CUE_RE.search(head))
    has_invitro = bool(_EXPERIMENTAL_CELL_RE.search(head))
    if has_animal and has_invitro:
        return "preclinical"
    if has_animal:
        return "animal"
    if has_invitro:
        return "in_vitro"
    return ""


def source_is_strictly_preclinical(packet: SourcePacket) -> bool:
    """Distinguish animal-only or in-vitro-only studies/reviews from human clinical trials or mixed-evidence reviews."""
    return bool(_preclinical_kind(packet))


def _detect_animal_model_phrase(packet: SourcePacket) -> str:
    head = f"{packet.title}\n{packet.abstract}"
    for pattern in (
        r"\b(?:high[\-\s]fat[\-\s]diet|fructose[\-\s]fed|diabetic|obese|aged|wistar|sprague[\-\s]?dawley|c57bl/6\w*|balb/c)\s+(?:mice|rats)\b",
        r"\b(?:mice|rats|zebrafish|rabbits|rodents)\b",
    ):
        m = re.search(pattern, head, re.IGNORECASE)
        if m:
            return m.group(0).lower()
    return "animal models"


def split_multi_sentence_bullet(bullet: ClaimBullet) -> list[ClaimBullet]:
    """Split a multi-sentence bullet into single-sentence bullets preserving quote & metadata."""
    cleaned = _norm_ws(bullet.text)
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(cleaned) if len(s.strip()) >= 20]
    if len(sentences) <= 1:
        return [bullet]
    return [
        ClaimBullet(
            text=sent,
            source_quote=bullet.source_quote,
            heading=bullet.heading,
            subsection=bullet.subsection,
            claim_kind=bullet.claim_kind,
            evidence_scope=bullet.evidence_scope,
            certainty_quote=bullet.certainty_quote,
        )
        for sent in sentences
    ]


def normalize_draft_plan(plan: DraftPlan, packet: SourcePacket) -> DraftPlan:
    """Deterministically clean inline citations, split multi-sentence bullets, drop meta-text, and sync animal scope."""
    if plan.action == "skip":
        return plan

    preclinical_kind = _preclinical_kind(packet)
    strictly_preclinical = bool(preclinical_kind)
    model_phrase = _detect_animal_model_phrase(packet) if preclinical_kind in {"animal", "preclinical"} else ""
    source_corpus = f"{packet.title}\n{packet.abstract}\n{packet.body_markdown}"
    aliases = extract_entity_aliases(plan.target_entity, source_corpus)

    normalized_bullets: list[ClaimBullet] = []
    seen_texts: set[str] = set()

    for raw_bullet in plan.bullets:
        # Clean inline publisher citations from visible text (leave source_quote verbatim!)
        cleaned_text = _norm_ws(_INLINE_CITE_RE.sub("", raw_bullet.text))
        cleaned_text = re.sub(r"\s+([.,;:])", r"\1", cleaned_text)
        # Strip trailing markdown footnote if LLM added one (renderer owns numbering)
        cleaned_text = re.sub(r"\[\^\d+\]\s*$", "", cleaned_text).strip()
        if cleaned_text and cleaned_text[-1] not in ".!?":
            cleaned_text += "."

        working = ClaimBullet(
            text=cleaned_text,
            source_quote=_norm_ws(raw_bullet.source_quote),
            heading=raw_bullet.heading.strip() or "## Healing Properties",
            subsection=_normalize_subsection(raw_bullet.subsection),
            claim_kind=raw_bullet.claim_kind,
            evidence_scope=raw_bullet.evidence_scope,
            certainty_quote=_norm_ws(raw_bullet.certainty_quote),
        )

        # One archived record owns its finding and any immediately following
        # qualification. Splitting duplicates evidence or detaches the caveat.
        units = [working] if packet.archive_sha256 else split_multi_sentence_bullet(working)
        for single in units:
            if not packet.archive_sha256 and _META_TEXT_RE.search(single.text):
                plan.normalization_notes.append(f"dropped_meta_text:{single.text[:60]}")
                continue

            # Enforce explicit species/preclinical scope on strictly preclinical source findings
            if not packet.archive_sha256 and strictly_preclinical and single.claim_kind == "source_finding":
                if preclinical_kind == "in_vitro":
                    if single.evidence_scope in {"unknown", "human"}:
                        single.evidence_scope = "in_vitro"
                    if not _CELL_CUE_RE.search(single.text):
                        lowered_first = single.text[0].lower() + single.text[1:] if single.text else ""
                        single.text = f"In vitro, {lowered_first}"
                        plan.normalization_notes.append("prefixed_cell_scope")
                else:
                    if single.evidence_scope in {"unknown", "human"}:
                        single.evidence_scope = "animal"
                    if not _ANIMAL_CUE_RE.search(single.text) and not (
                        preclinical_kind == "preclinical" and _CELL_CUE_RE.search(single.text)
                    ):
                        lowered_first = single.text[0].lower() + single.text[1:] if single.text else ""
                        single.text = f"In {model_phrase}, {lowered_first}"
                        plan.normalization_notes.append("prefixed_animal_scope")

            dedup_key = single.text.lower()
            if dedup_key in seen_texts:
                continue
            seen_texts.add(dedup_key)
            normalized_bullets.append(single)

    # Prune stray off-entity bullets when valid on-entity bullets exist
    if not packet.archive_sha256 and aliases and len(normalized_bullets) > 1:
        on_entity = [
            b
            for b in normalized_bullets
            if any(
                re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", f"{b.text} {b.source_quote}", re.IGNORECASE)
                for alias in aliases
            )
        ]
        if on_entity and len(on_entity) < len(normalized_bullets):
            dropped = len(normalized_bullets) - len(on_entity)
            plan.normalization_notes.append(f"pruned_off_entity_bullets:{dropped}")
            normalized_bullets = on_entity

    plan.bullets = normalized_bullets

    # Copy specific recorded study_type verbatim if model left it blank
    if packet.study_type and not plan.study_type:
        plan.study_type = packet.study_type

    return plan


def _background_context(body: str, quote: str) -> bool:
    """Reject references, author claims and unattributed discussion results."""
    body = re.split(r"(?:#{1,6}\s+|[.!?]\s+)(?:References|Bibliography)\b", body, maxsplit=1, flags=re.I)[0]
    norm_quote = _norm_for_quote(quote)
    if not norm_quote:
        return False
    if re.search(r"\b(?:we|our|ours|this study|current study|present study)\b", quote, re.I):
        return False
    for name, source in ((r"(?:Introduction|Background)", body[:16000]), ("Discussion", body)):
        heading = re.search(rf"(?:^|#{{1,6}}\s+|[.!?]\s+)(?:\d+\.?\s+)?{name}\b", source, re.I | re.M)
        if not heading:
            continue
        section = re.split(
            r"#{1,6}\s+|[.!?]\s+(?:Methods|Materials and methods|Results|Discussion|References|Bibliography)\b",
            body[heading.end() : heading.end() + 14000],
            maxsplit=1,
            flags=re.I,
        )[0]
        if norm_quote in _norm_for_quote(section) and (
            name != "Discussion"
            or re.search(
                r"\b(?:prior|previous|earlier|other)\s+(?:research|work|studies|trials|experiments|reports)\b",
                quote,
                re.I,
            )
        ):
            return True
    return False


def _explicit_counts(text: str) -> set[str]:
    return {a or b for a,b in re.findall(
        r"\bn\s*=\s*(\d+)(?![\w%]|[.,]\d|\s*(?:days?|weeks?|mg)\b)|"
        r"(?<![\w.,])(\d+)\s+(?:(?:randomized|healthy|older|male|female|adult)\s+){0,2}"
        r"(?:patients|participants|adults|mice|rats|volunteers|children|men|women|subjects)\b",text,re.I)}


def _sample_sizes(text: str) -> set[str]:
    """Explicit sample counts only. Leave effect sizes, dates and doses alone."""
    return {
        value.replace(",", "")
        for value in re.findall(
            r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+)\s+(?:patients|participants|subjects|volunteers)\b",
            text, re.I,
        )
    }


# Only pair an estimate with its adjacent two-sided 95% CI and p-value.
# Keep tests of heterogeneity, subgroups and different endpoints separate.
_DECIMAL = r"[+−–-]?\s*(?:\d+(?:\.\d+)?|\.\d+)"
_INTERVAL = re.compile(
    rf"\b(SMD|WMD|MD|RR|OR|HR)\s*[:=,]?\s*{_DECIMAL}\s*(?:[a-zµμ%/]+(?:\s*/\s*[a-zµμ%]+)?)?[,;]\s*"
    rf"95\s*%\s*CI\s*[:,=]?\s*[\[(]?\s*({_DECIMAL})\s*(?:to|,|;|~|→|–|—|-)\s*({_DECIMAL})\s*"
    r"[\])]?[;,]\s*p\s*([=<>])\s*(0?\.\d+)(?![\deE])", re.I,
)


# Compare labelled values and adjacent intervals as tuples. A bag of numbers
# alone cannot detect transposed effects, ratio types or significance operators.
_EFFECT = re.compile(
    rf"\b(SMD|WMD|MD|RR|OR|HR|HedgesG)\s*(?::|=|,|of\b|was\b)?\s*({_DECIMAL})(?![\deE]|\.\d)"
    rf"(?:\s*(?:[a-zµμ%/]+(?:\s*/\s*[a-zµμ%]+)?)?\s*[,;(]?\s*95\s*%\s*CI\s*[:,=]?\s*[\[(]?\s*"
    rf"({_DECIMAL})\s*(?:to|,|;|~|→|–|—|-)\s*({_DECIMAL})(?![\deE]))?", re.I,
)
_PVALUE = re.compile(r"\bp(?:[ -]?value)?\s*([=<>≤≥])\s*(0?\.\d+)(?![\deE])", re.I)
_HETEROGENEITY = re.compile(r"\bI\s*(?:2|²)\s*[=≈:]\s*(\d+(?:\.\d+)?)\s*%", re.I)


def _statistic_issue(text: str, quote: str) -> str:
    def decimal(raw: str) -> str:
        return re.sub(r"\s+", "", raw).replace("−", "-").replace("–", "-").lstrip("+")

    def estimates(value: str):
        value = re.sub(r"\bHedge[’']?s[’']? g\b", "HedgesG", value, flags=re.I)
        # Do not interpret a PDF running header as the upper confidence bound.
        value = re.sub(r"(?<=to )Page \d+ of \d+ (?=[−–+\d-])", "", value)
        for phrase, abbreviation in (
            ("standardized mean difference", "SMD"),
            ("standardised mean difference", "SMD"),
            ("standard mean difference", "SMD"),
            ("weighted mean difference", "WMD"),
            ("mean difference", "MD"),
            ("risk ratio", "RR"),
            ("relative risk", "RR"),
            ("odds ratio", "OR"),
            ("hazard ratio", "HR"),
        ):
            value = re.sub(rf"\b{phrase}\b", abbreviation, value, flags=re.I)
        # Collapse parenthetical repeat after phrase expansion: "SMD (SMD) of -0.55" -> "SMD of -0.55"
        value = re.sub(r"\b(SMD|WMD|MD|RR|OR|HR)\s*\(\s*\1\s*\)", r"\1", value, flags=re.I)
        # Normalize "MD (95% CI) of -9.62 (-12.47, -6.76)" -> "MD -9.62 (95% CI -12.47 to -6.76)"
        value = re.sub(
            rf"\b(SMD|WMD|MD|RR|OR|HR|HedgesG)\s*\(\s*95\s*%\s*CI\s*\)\s*(?:of\b|was\b|[:=])?\s*"
            rf"({_DECIMAL})\s*\(\s*({_DECIMAL})\s*(?:to|,|;|~|→|–|—|-)\s*({_DECIMAL})\s*\)",
            r"\1 \2 (95% CI \3 to \4)",
            value,
            flags=re.I,
        )
        for measure, effect, left, right in _EFFECT.findall(value):
            # Lowercase 'or' is normally a conjunction, e.g. "two or 3".
            if measure == "or":
                continue
            yield measure.upper(), decimal(effect), decimal(left), decimal(right)

    source = set(estimates(quote))
    for row in estimates(text):
        if row[2] and row not in source:
            return "unsupported_effect_interval"
        if not any(other[:2] == row[:2] for other in source):
            return "unsupported_effect_measure"
    for pattern, error in [(_PVALUE, "unsupported_p_value"), (_HETEROGENEITY, "unsupported_heterogeneity")]:
        if not set(pattern.findall(text)) <= set(pattern.findall(quote)):
            return error
    return ""


def _discordant_interval(text: str) -> bool:
    def number(value: str) -> float:
        return float(re.sub(r"\s+", "", value).replace("−", "-").replace("–", "-"))

    for match in _EFFECT.finditer(text):
        measure, estimate, low, high = match.groups()
        if not low or not high:
            continue
        left, right = number(low), number(high)
        if not left <= number(estimate) <= right:
            return True
        null = 1 if measure.upper() in {"RR", "OR", "HR"} else 0
        prefix = re.split(r"[.;]|\band\b", text[:match.start()])[-1][-100:]
        if (left < null < right and re.search(r"\bsignificantly (?:increased|decreased|lowered|reduced|improved)\b",
                                              prefix, re.I)
                and not re.search(r"\b(?:not|no|non[- ])", prefix, re.I)):
            return True
    for measure, low, high, op, raw in _INTERVAL.findall(text):
        null = 1 if measure.upper() in {"RR", "OR", "HR"} else 0
        left, right, p = number(low), number(high), float(raw)
        # Rounded bounds equal to the null are ambiguous.
        if left > right:
            return True
        if left < null < right and (op in {"<", "="} and p < .05 or op == "<" and p == .05):
            return True
        if (right < null or left > null) and op in {">", "="} and p > .05:
            return True
    return False


def _needs_statistical_review(text: str) -> bool:
    """Flag simple contradictions under the conventional 0.05 threshold for review."""
    if (re.search(r"\b(?:not|never|did not) reach (?:statistical )?significance", text, re.I)
            and re.search(r"\bp\s*<\s*0?\.0(?:5\b|[0-4])", text, re.I)
            and re.search(r"\bp\s*>\s*0?\.05\b", text, re.I)):
        return True
    if _discordant_interval(text):
        return True
    values = re.findall(r"\bp\s*([=<])\s*(0?\.\d+)(?![\deE])", text, re.I)
    if len(values) != 1:
        return False
    op, raw = values[0]
    value = float(raw)
    if re.search(r"\blost (?:statistical )?significance\b", text, re.I):
        return value < 0.05 or (op == "<" and value == 0.05)
    return (
        op == "=" and value > 0.05
        and bool(re.search(r"\bsignificantly\s+(?:lower|higher|increased|decreased|improved|reduced)\b", text, re.I))
        and not re.search(r"\b(?:not|no|never)\b|non[- ]significantly", text, re.I)
    )


# A raw mean difference is expressed on an outcome scale. A standardized
# difference (SMD) and ratios are dimensionless and must be treated separately.
_RAW_MD = re.compile(
    r"\b(?:W?MD|(?:weighted )?mean difference)\s*(?:of\s*|[:=]\s*)?[−–+-]?\s*(\d+(?:\.\d+)?)", re.I,
)
_UNIT = (
    r"(%|kg\s*/\s*m[²2]|(?:[µμunmkp]?g|[µμunmp]?mol|[µμm]?L|[cm]?m|IU|U)(?:\s*/\s*(?:[mdµμ]?L|kg|g|day))?"
    r"|mmHg|bpm|points?|units?|hours?|minutes?|seconds?|days?|weeks?|months?|years?)(?![\w/])"
)
_CAVEAT = re.compile(
    r"\b(?:insufficient evidence|evidence.{0,90}?(?:limited|inconclusive)|"
    r"(?:research|studies|trials) (?:are|is) (?:needed|required)|"
    r"should not be interpreted|further research|more research)\b", re.I,
)


def _measurement_issue(text: str, quote: str) -> str:
    for magnitude in _RAW_MD.findall(text):
        # A unit may follow the estimate in prose ("by 1.27 days (MD -1.27)").
        # Never borrow the units of a different number or a confidence level.
        pattern = re.compile(rf"(?<![\d.]){re.escape(magnitude)}\s*{_UNIT}(?!\s*CI\b)", re.I)

        def units(value: str, pattern=pattern) -> set[str]:
            return {re.sub(r"\s*/\s*", "/", u.lower().replace("μ", "µ")) for u in pattern.findall(value)}

        reported = units(text)
        if not reported:
            return "missing_measurement_unit"
        if not reported <= units(quote):
            return "unsupported_measurement_unit"
    return ""


_SUBGROUP_NULL = re.compile(
    r"\bsubgroup (?:analysis|analyses|results)\b[^.!?]{0,280}"
    r"\b(?:no (?:statistically )?significant|did not significantly|not statistically significant)\b[^.!?]{0,150}",
    re.I,
)


_DURATION = re.compile(r"(?<![\w.−+–-])(\d+)[- ](day|week|month|year)s?\b", re.I)


def _qualify_duration(text: str, qualifier: str) -> str:
    """Only separately sourced follow-up durations may use this exception."""
    if not re.search(r"\b(?:follow[- ]up|duration|assessed|study period)\b", qualifier, re.I):
        return text
    attested = {(n, u.lower()) for n,u in _DURATION.findall(qualifier)}
    return _DURATION.sub(lambda m: "period" if (m[1],m[2].lower()) in attested else m[0], text)


def _subgroup_omitted(overview: str, bullets: list[ClaimBullet]) -> bool:
    """A pooled benefit needs review when an explicit subgroup exception is unsourced."""
    for match in _SUBGROUP_NULL.finditer(overview):
        if not any(
            _norm_for_quote(match[0]) in _norm_for_quote(b.source_quote + " " + b.certainty_quote)
            and re.search(r"\b(no|not|unchanged|non[- ]?significant)\b", b.text, re.I)
            for b in bullets
        ):
            return True
    return False


def _mismatched_certainty(text: str, qualifier: str) -> bool:
    """Require a shared outcome when a grade lists specific endpoints."""
    if not re.search(r"\b(?:certainty|evidence quality|quality of evidence|GRADE)\b", text, re.I):
        return False
    listed = re.search(r"\boutcomes? (?:including|for|were)\b(.+)", qualifier, re.I)
    if not listed:
        return False
    endpoints = set(re.findall(r"\b(?:[A-Z]{2,}[a-z0-9]*|[A-Z][a-z][A-Z]\d[a-z])\b", listed[1]))
    endpoints -= {"CI", "GRADE", "RCT", "MD", "SMD", "RR", "OR", "HR"}
    if len(endpoints) < 2:
        return False
    shared = {word.lower() for word in re.findall(r"\b[a-zA-Z]{5,}\b", listed[1])} & set(
        re.findall(r"\b[a-z]{5,}\b", text.lower()))
    shared -= {"evidence","moderate","certainty","outcomes","quality","rated","downgraded","including","several"}
    return not shared and not any(re.search(rf"\b{re.escape(e)}\b", text) for e in endpoints)


def _overclaim(text: str, quote: str) -> str:
    # An acronym with one changed letter can name a different clinical instrument.
    for name in re.findall(r"\b([A-Z][A-Z0-9-]{2,12}) (?i:test|scale|score)s?\b", text):
        if not re.search(rf"\b{re.escape(name)}\b", quote):
            return "outcome_instrument_review"
    if (re.search(r"\b(?:equivalent|equally effective|non[- ]?inferior)\b", text, re.I)
            and not re.search(r"\b(?:equivalence|non[- ]?inferiority)\b", quote, re.I)):
        return "equivalence_review"
    if (re.search(r"\b(?:no (?:serious |major )?(?:adverse events?|side effects?|harms?)|"
                  r"safe|well[- ]tolerated|free of side effects)\b", text, re.I)
            and re.search(r"\b(?:did not (?:assess|report|record|monitor)|not (?:assessed|reported|recorded|monitored)|"
                          r"no (?:safety )?data|unreported|reporting was absent)\b", quote, re.I)):
        return "safety_reporting_review"
    return ""


def validate_draft_plan(plan: DraftPlan, packet: SourcePacket) -> ValidationReport:
    """Validate a normalized DraftPlan against strict grounding, scope, and policy invariants."""
    errors: list[str] = []
    warnings: list[str] = []

    if plan.action not in {"update_existing", "create_new", "skip"}:
        errors.append(f"invalid_action:{plan.action}")
        return ValidationReport(valid=False, errors=errors, warnings=warnings)

    if plan.action == "skip":
        if not plan.skip_reason:
            warnings.append("skip_without_reason")
        return ValidationReport(valid=True, errors=errors, warnings=warnings)

    if re.match(r"^\s*(?:retracted|withdrawn|retraction)\b", packet.title, re.I):
        errors.append("withdrawn_source_requires_review")

    if not plan.target_path or not plan.target_path.endswith(".md"):
        errors.append("invalid_target_path")
    if plan.target_path.startswith("/") or ".." in plan.target_path.split("/"):
        errors.append("unsafe_target_path")
    if not plan.target_entity:
        errors.append("missing_target_entity")
    if not plan.bullets:
        errors.append("no_bullets")

    # Study type contract: specific recorded study_type must match verbatim
    recorded_st = packet.study_type.strip()
    if recorded_st and recorded_st.lower() not in {"article", "research article", "original article"} and plan.study_type.strip().lower() != recorded_st.lower():
        errors.append(f"study_type_mismatch:expected={recorded_st!r},got={plan.study_type!r}")

    source_corpus = f"{packet.title}\n{packet.abstract}\n{packet.body_markdown}"
    norm_source = _norm_for_quote(packet.body_markdown if packet.archive_sha256 else source_corpus)
    aliases = extract_entity_aliases(plan.target_entity, source_corpus)
    preclinical_kind = _preclinical_kind(packet)
    strictly_preclinical = bool(preclinical_kind)

    if packet.archive_sha256 and len(plan.bullets) > 1 and all(_CAVEAT.search(b.text) for b in plan.bullets):
        errors.append("bullet[0]:repeated_caveats_without_results")
    if packet.archive_sha256 and _subgroup_omitted(packet.body_markdown[:8500], plan.bullets):
        errors.append("subgroup_null_review")
    # Numeric disease names in verified context are labels, never effect sizes.
    overview = packet.title + " " + packet.body_markdown[:5200]
    identifiers = [label for label in ("COVID-19", "SARS-CoV-2", "type 2 diabetes", "type 2 diabetic")
                   if re.search(rf"\b{re.escape(label)}\b", overview, re.I)]
    for idx, b in enumerate(plan.bullets):
        if b.claim_kind == "background_fact":
            # Cite the verified secondary source. A marker alone cannot establish
            # that the underlying research has been checked independently.
            marker = re.search(r"\[\s*\d{1,3}(?:\s*[,–-]\s*\d{1,3})*\s*\]|\([A-Z][^()]{1,75}\b(?:19|20)\d{2}[a-z]?\)",
                               b.source_quote)
            page = rf"(?<!\w){re.escape(plan.target_entity)}(?!\w)"
            verified = _background_context(packet.body_markdown, b.source_quote)
            if (not packet.archive_sha256 or packet.coverage != "full" or not marker
                    or len(plan.bullets) != 1 or b.evidence_scope != "review_summary"
                    or not verified or not re.search(page, b.source_quote, re.I)
                    or not re.search(page, b.text, re.I) or re.search(r"[\d\[\]<>]", b.text)):
                errors.append(f"bullet[{idx}]:unverified_background")
        if len(b.text) < 15:
            errors.append(f"bullet[{idx}]:text_too_short")
        if issue := _overclaim(b.text, b.source_quote):
            errors.append(f"bullet[{idx}]:{issue}")
        if not b.source_quote or len(b.source_quote) < 15:
            errors.append(f"bullet[{idx}]:missing_source_quote")
        elif _norm_for_quote(b.source_quote) not in norm_source:
            errors.append(f"bullet[{idx}]:ungrounded_source_quote")

        if b.certainty_quote and (len(b.certainty_quote) < 15 or _norm_for_quote(b.certainty_quote) not in norm_source):
            errors.append(f"bullet[{idx}]:ungrounded_certainty_quote")
        if packet.archive_sha256:
            if _mismatched_certainty(b.text, b.certainty_quote):
                errors.append(f"bullet[{idx}]:certainty_outcome_review")
            grade = re.search(r"\b(very low|low|moderate|high)[- ]certainty\b", b.text, re.I)
            if grade and grade[1].lower() not in (b.certainty_quote + " " + b.source_quote).lower():
                errors.append(f"bullet[{idx}]:unsupported_certainty")

        counts = _sample_sizes(b.text)
        if counts:
            quoted = {v.replace(",", "") for v in re.findall(
                r"(?<![\w.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?!\w|[.,]\d)", b.source_quote
            )}
            if not counts <= quoted:
                errors.append(f"bullet[{idx}]:sample_size_missing_from_quote")

        if packet.archive_sha256:
            def numbers(value: str, source_quote=b.source_quote) -> set[str]:
                # Preserve the sign of negative effects, allow typographic minus signs.
                cleaned = re.sub(r"(?<=\d),(?=\d{3}\b)", "", value.replace("−", "-"))
                cleaned = re.sub(r"(?<!\d)-\s+(?=\d)", "-", cleaned)
                # Distinguish an en dash used as a minus from a numeric range.
                cleaned = re.sub(r"(?<!\d)–\s*(?=\d)", "-", cleaned)
                if re.search(r"\b(?:T2D(?:M)?|type[ -]2 diabetes)\b", source_quote + " " + packet.title, re.I):
                    cleaned = re.sub(r"\btype[ -]2 diabetes\b", "T2D", cleaned, flags=re.I)
                cleaned = re.sub(rf"(?<!\w){re.escape(plan.target_entity.rstrip('s'))}s?(?!\w)", "", cleaned, flags=re.I)
                for label in identifiers:
                    cleaned = re.sub(rf"\b{re.escape(label)}\b(?![.]\d)", "condition", cleaned, flags=re.I)
                return set(re.findall(r"(?<!\w)-?\d+(?:\.\d+)?", cleaned))
            if not _explicit_counts(b.text) <= _explicit_counts(b.source_quote):
                errors.append(f"bullet[{idx}]:unverified_sample_count")
            stated = numbers(_qualify_duration(b.text, b.certainty_quote))
            quoted_numbers = numbers(b.source_quote)
            # Magnitude in prose can repeat a signed estimate. Still require the
            # actual negative estimate to appear in both the claim and its quote.
            for magnitude in re.findall(r"\b(?:shortened|decreased|reduced|lowered)\b[^()]{0,70}\bby (\d+(?:\.\d+)?)", b.text, re.I):
                if "-" + magnitude in stated & quoted_numbers:
                    stated.discard(magnitude)
            if not stated <= quoted_numbers:
                errors.append(f"bullet[{idx}]:unsupported_number")
            if re.search(r"\b(first[- ]line|should (?:take|use)|recommended dose)\b", b.text, re.I):
                errors.append(f"bullet[{idx}]:clinical_advice")
            if re.search(r"\b(?:source quote|provided excerpt|selected passage|the prompt)\b", b.text, re.I):
                errors.append(f"bullet[{idx}]:editorial_language")
            if b.claim_kind not in {"source_finding", "background_fact"} or b.evidence_scope == "unknown":
                errors.append(f"bullet[{idx}]:unspecified_evidence")
            nano = rf"\bnano[- ]?{re.escape(plan.target_entity)}\b"
            formulation_context = b.source_quote if b.claim_kind == "background_fact" else packet.title
            if re.search(nano, formulation_context, re.I) and not re.search(nano, b.text, re.I):
                errors.append(f"bullet[{idx}]:missing_formulation")
            if b.claim_kind == "background_fact":
                if _background_scope_changed(b.source_quote, b.text):
                    errors.append(f"bullet[{idx}]:background_scope_review")
            elif strictly_preclinical and (b.evidence_scope == "human" or _HUMAN_CUE_RE.search(b.text)):
                errors.append(f"bullet[{idx}]:human_claim_from_animal_evidence")
            if packet.subject_scope == "cell" and b.claim_kind != "background_fact" and not _CELL_CUE_RE.search(b.text):
                errors.append(f"bullet[{idx}]:missing_cell_scope")
            if issue := _statistic_issue(b.text, b.source_quote):
                errors.append(f"bullet[{idx}]:{issue}")
            if _EDITORIAL_PAGE_RE.search(b.text):
                errors.append(f"bullet[{idx}]:editorial_language")
            if issue := _measurement_issue(b.text, b.source_quote):
                errors.append(f"bullet[{idx}]:{issue}")
            if re.search(r"\bp\s*=\s*0?\.0+(?![\deE])", b.text, re.I):
                errors.append(f"bullet[{idx}]:rounded_zero_p_value")
            if _needs_statistical_review(b.source_quote):
                errors.append(f"bullet[{idx}]:conflicting_source_statistics")
        if _needs_statistical_review(b.text):
            errors.append(f"bullet[{idx}]:check_significance_against_results")

        if b.evidence_scope == "animal" and not strictly_preclinical and not _ANIMAL_CUE_RE.search(b.text):
            errors.append(f"bullet[{idx}]:missing_animal_species_scope")

        if _META_TEXT_RE.search(b.text):
            errors.append(f"bullet[{idx}]:review_meta_text")

        cleaned_heading = b.heading.strip()
        if not _HEADING_H2_RE.match(cleaned_heading):
            errors.append(f"bullet[{idx}]:invalid_heading:{b.heading!r}")

        cleaned_sub = _normalize_subsection(b.subsection)
        if cleaned_heading.lower() == "## healing properties":
            if not cleaned_sub:
                errors.append(f"bullet[{idx}]:missing_property_subsection")
            elif cleaned_sub.lower() in GENERIC_SUBSECTIONS:
                errors.append(f"bullet[{idx}]:generic_subsection:{cleaned_sub}")

        if aliases and not any(
            re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", f"{b.text} {b.source_quote}", re.IGNORECASE)
            for alias in aliases
        ):
            errors.append(f"bullet[{idx}]:missing_entity_mention")

        if strictly_preclinical and b.claim_kind == "source_finding":
            if preclinical_kind == "animal" and not _ANIMAL_CUE_RE.search(b.text):
                errors.append(f"bullet[{idx}]:missing_animal_species_scope")
            elif preclinical_kind == "in_vitro" and not _CELL_CUE_RE.search(b.text):
                if packet.subject_scope != "cell" or not packet.archive_sha256:
                    errors.append(f"bullet[{idx}]:missing_cell_scope")
            elif (
                preclinical_kind == "preclinical"
                and not _ANIMAL_CUE_RE.search(b.text)
                and not _CELL_CUE_RE.search(b.text)
            ):
                errors.append(f"bullet[{idx}]:missing_animal_species_scope")

    return ValidationReport(valid=not errors, errors=errors, warnings=warnings)

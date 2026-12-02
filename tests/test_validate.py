from __future__ import annotations

from wiki_research_publisher.models import ClaimBullet, DraftPlan, SourcePacket
from wiki_research_publisher.validate import (
    extract_entity_aliases,
    normalize_draft_plan,
    source_is_strictly_preclinical,
    validate_draft_plan,
)


def test_extract_entity_aliases_detects_paper_defined_abbreviation() -> None:
    text = "Green tea extract (GTE) improved lipid oxidation in 40 adults."
    aliases = extract_entity_aliases("Green Tea Extract", text)
    assert "green tea extract" in aliases
    assert "gte" in aliases


def test_normalize_splits_sentences_drops_meta_and_adds_animal_scope() -> None:
    packet = SourcePacket(
        title="Berberine Reduces Hepatic Steatosis in High-Fat-Diet Mice",
        url="https://example.org/berb",
        study_type="Animal Study: In Vivo",
        abstract=(
            "High-fat-diet mice received berberine for 8 weeks. "
            "Berberine lowered liver triglycerides by 34%. Berberine activated hepatic AMPK signaling."
        ),
    )
    assert source_is_strictly_preclinical(packet) is True

    plan = DraftPlan(
        action="update_existing",
        target_path="Natural Healing/Berberine.md",
        target_entity="Berberine",
        study_type="Animal Study: In Vivo",
        bullets=[
            ClaimBullet(
                text="Berberine lowered liver triglycerides by 34% [12]. Berberine activated hepatic AMPK signaling.",
                source_quote="Berberine lowered liver triglycerides by 34%. Berberine activated hepatic AMPK signaling.",
                heading="## Healing Properties",
                subsection="Lipid Metabolism",
            ),
            ClaimBullet(
                text="This review discusses future clinical research opportunities for berberine.",
                source_quote="Berberine lowered liver triglycerides by 34%.",
                heading="## Healing Properties",
                subsection="Lipid Metabolism",
            ),
        ],
    )

    normalized = normalize_draft_plan(plan, packet)
    assert len(normalized.bullets) == 2
    assert all("high-fat-diet mice" in b.text.lower() for b in normalized.bullets)
    assert all("[12]" not in b.text for b in normalized.bullets)
    assert all(b.evidence_scope == "animal" for b in normalized.bullets)

    report = validate_draft_plan(normalized, packet)
    assert report.valid is True
    assert report.errors == []


def test_validate_rejects_ungrounded_quote_generic_subsection_and_study_type_drift() -> None:
    packet = SourcePacket(
        title="Curcumin RCT in Adults",
        url="https://example.org/curc",
        study_type="Human Study: Randomized Controlled Trial",
        abstract="Curcumin lowered CRP by 1.2 mg/L in 80 adult patients.",
    )
    plan = DraftPlan(
        action="update_existing",
        target_path="Natural Healing/Curcumin.md",
        target_entity="Curcumin",
        study_type="Review",  # Violates recorded study_type contract
        bullets=[
            ClaimBullet(
                text="Curcumin cured all inflammation completely.",
                source_quote="This quote does not exist in the paper at all.",
                heading="## Healing Properties",
                subsection="Preclinical Evidence",  # Generic forbidden subsection
            )
        ],
    )
    report = validate_draft_plan(plan, packet)
    assert report.valid is False
    assert any("study_type_mismatch" in e for e in report.errors)
    assert any("ungrounded_source_quote" in e for e in report.errors)
    assert any("generic_subsection" in e for e in report.errors)


def test_mixed_review_is_not_treated_as_strictly_preclinical() -> None:
    packet = SourcePacket(
        title="Polyphenols in Human Trials and Mouse Models: A Systematic Review",
        url="https://example.org/rev",
        study_type="Systematic Review",
        abstract="We reviewed 15 human randomized trials and 20 mouse models.",
    )
    assert source_is_strictly_preclinical(packet) is False

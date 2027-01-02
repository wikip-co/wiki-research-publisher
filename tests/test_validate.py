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


def test_effects_cannot_borrow_statistics_from_a_different_measure():
    from wiki_research_publisher.validate import _statistic_issue

    source = "RR = 0.42; 95% CI, [0.32, 0.54]; P<0.00001; I2 = 0%. HR 0.54, 95% CI [0.12, 2.42]."
    assert not _statistic_issue("RR 0.42, 95% CI 0.32 to 0.54, p < 0.00001, I²=0%", source)
    assert _statistic_issue("RR 0.42, 95% CI [0.12, 2.42]", source) == "unsupported_effect_interval"
    assert _statistic_issue("RR 0.54", source) == "unsupported_effect_measure"
    assert _statistic_issue("P > 0.00001", source) == "unsupported_p_value"
    assert _statistic_issue("I²=95%", source) == "unsupported_heterogeneity"
    assert _statistic_issue("SMD 2.30", "SMD −2.30, 95% CI [1.00, 2.30]")
    assert not _statistic_issue("MD -2.30 days", "MD = −2.30 days")


def test_qualifications_and_pdf_measurements():
    from wiki_research_publisher.validate import (
        _measurement_issue,
        _statistic_issue,
        _subgroup_omitted,
    )

    quote = "Subgroup analysis found no significant change in the older group."
    assert _subgroup_omitted(quote, [ClaimBullet("Ginger improved scores.", "Overall scores improved.", "", "")])
    assert not _subgroup_omitted(quote, [ClaimBullet("No significant benefit in older adults.", quote, "", "")])
    assert not _measurement_issue("WMD 0.95 pg/mL", "WMD: 0.95 pg/mL")
    assert _measurement_issue("WMD 0.95 ng/mL", "WMD: 0.95 pg/mL")
    assert not _statistic_issue("WMD 7.91 mg/dL, 95% CI 4.41 to 11.40",
                                "WMD: 7.91 mg/dL; 95% CI: 4.41 to Page 6 of 13 11.40")
    assert _statistic_issue("Hedge's g = 0.2", "Hedge’s g = -0.2")
    assert _statistic_issue("P value > 0.02", "Pvalue = 0.02")


def test_significance_cannot_cross_null_even_when_no_p_is_reported():
    from wiki_research_publisher.validate import _needs_statistical_review, _qualify_duration

    assert _needs_statistical_review("Treatment significantly decreased SBP (MD: −6.65 mmHg; 95% CI [−11.72; 1.59]).")
    assert not _needs_statistical_review("Treatment non-significantly reduced SBP (MD: −6.65 mmHg; 95% CI [−11.72; 1.59]).")
    assert _needs_statistical_review("MD: 1.20 mg/L; 95% CI [0.10; 0.80].")
    qualifier = "Follow-up was limited to a 7-day period."
    assert _qualify_duration("After 7 days, MD 7 mg", qualifier) == "After period, MD 7 mg"
    assert _qualify_duration("7 weeks later", qualifier) == "7 weeks later"


def test_grade_cannot_be_transferred_from_a_list_of_unrelated_outcomes():
    from wiki_research_publisher.validate import _mismatched_certainty
    quote = "The evidence quality of 9 outcomes including TC, TG, LDL, body weight, BMI was low."
    assert _mismatched_certainty("HbA1c improved with low certainty.", quote)
    assert not _mismatched_certainty("LDL decreased with low certainty.", quote)
    assert not _mismatched_certainty("Body weight decreased with low certainty.", quote)


def test_absence_of_reporting_cannot_establish_safety_or_equivalence():
    from wiki_research_publisher.validate import _overclaim
    assert _overclaim("No adverse events occurred.", "Two trials did not report adverse events.")
    assert _overclaim("The treatment was equivalent to control.", "No significant difference was found.")
    assert not _overclaim("Adverse events were not reported.", "Two trials did not report adverse events.")
    assert not _overclaim("No serious adverse events occurred.", "No serious adverse events occurred.")


def test_body_mass_index_unit():
    from wiki_research_publisher.validate import _measurement_issue
    assert not _measurement_issue("WMD = –0.36 kg/m2", "WMD = – 0.36 kg/m2")
    assert _measurement_issue("WMD = –0.36 kg", "WMD = – 0.36 kg/m2")


def test_outcome_instrument_must_be_in_its_own_quote():
    from wiki_research_publisher.validate import _overclaim
    quote = "Treatment led to higher BBB test scores."
    assert _overclaim("The BBS test improved.", quote) == "outcome_instrument_review"
    assert not _overclaim("The BBB test improved.", quote)


def test_hyphenated_entity_needs_spaced_form_in_paper():
    from wiki_research_publisher.validate import extract_entity_aliases

    assert "coenzyme q10" in extract_entity_aliases("Coenzyme-Q10", "Coenzyme Q10 trial")
    assert "coenzyme q10" not in extract_entity_aliases("Coenzyme-Q10", "Coenzyme Q100 trial")


def test_archived_outcome_keeps_qualification_attached():
    quote = "In cultured cells, ginger reduced oxidative stress."
    packet = SourcePacket(title="Cell study", url="https://example.org", archive_sha256="d"*64,
                          body_markdown=quote, subject_scope="cell")
    plan = DraftPlan(action="update_existing", target_entity="Ginger", target_path="ginger.md",
                     study_type="Study", bullets=[ClaimBullet(
                         text=quote+" The mechanism remains uncertain.", source_quote=quote,
                         evidence_scope="in_vitro", subsection="Oxidative stress")])
    normalized = normalize_draft_plan(plan, packet)
    assert len(normalized.bullets) == 1
    assert normalized.bullets[0].text.endswith("remains uncertain.")
    assert validate_draft_plan(normalized, packet).valid
    normalized.bullets[0].text += " Effects persisted for 17 days."
    assert any("unsupported_number" in e for e in validate_draft_plan(normalized, packet).errors)
    normalized.bullets[0].text = quote+" The source quote did not report duration."
    assert any("editorial_language" in e for e in validate_draft_plan(normalized, packet).errors)


def test_disease_identifier_requires_attested_wording():
    quote = "Ginger reduced pain in study participants."
    packet = SourcePacket(title="Type 2 diabetes trial", url="https://example.org", archive_sha256="e"*64,
                          body_markdown=quote)
    plan = DraftPlan(action="update_existing", target_entity="Ginger", target_path="ginger.md",
                     study_type="Study", bullets=[ClaimBullet(
                         text="Ginger reduced pain in adults with type 2 diabetic neuropathy.", source_quote=quote,
                         evidence_scope="human", subsection="Pain")])
    assert not validate_draft_plan(plan, packet).valid
    matched = SourcePacket(title="Type 2 diabetic neuropathy trial", url=packet.url,
                           archive_sha256=packet.archive_sha256, body_markdown=quote)
    assert validate_draft_plan(plan, matched).valid
    plan.bullets[0].text += " Pain dropped by 2 points."
    assert not validate_draft_plan(plan, matched).valid


def test_explicit_animal_review_scope():
    quote = "In these experiments ginger reduced swelling."
    packet = SourcePacket(title="Animal models of inflammation", url="https://example.org",
                          archive_sha256="f"*64, body_markdown=quote, subject_scope="animal")
    bullet = ClaimBullet(text="In a meta-analysis of animal studies, ginger reduced swelling.",
                         source_quote=quote, evidence_scope="animal", subsection="Swelling")
    plan = DraftPlan(action="update_existing", target_entity="Ginger", target_path="ginger.md",
                     study_type="Study", bullets=[bullet])
    assert validate_draft_plan(plan, packet).valid
    bullet.text = "Ginger reduced swelling. Animal studies are needed."
    assert not validate_draft_plan(plan, packet).valid


def test_interval_separators_pdf_unit_spacing_aliases_and_animal_model_variants():
    from wiki_research_publisher.validate import (
        _measurement_issue,
        _statistic_issue,
        extract_entity_aliases,
    )

    assert not _statistic_issue(
        "SMD = -0.906, 95% CI -1.543 to -0.269, P = 0.005",
        "SMD = -0.906, 95% CI = -1.543 ~ -0.269, P value = 0.005",
    )
    assert not _statistic_issue(
        "SMD -0.66, 95% CI -0.81 to -0.51",
        "SMD, -0.66; 95% CI (-0.81 → -0.51)",
    )
    assert not _statistic_issue(
        "WMD: -12.12 mg/dL, 95% CI: -23.14 to -1.09",
        "WMD: − 12.12 mg/ dL; 95% CI: − 23.14 to − 1.09",
    )
    assert not _statistic_issue(
        "SMD -0.55, 95% CI -0.76 to -0.34",
        "standardized mean difference (SMD) of −0.55 (95% CI –0.76 to −0.34)",
    )
    assert not _statistic_issue(
        "SMD 0.11, 95% CI -0.19 to 0.42",
        "standard mean difference (SMD) of 0.11 (95% CI − 0.19, 0.42)",
    )
    assert not _statistic_issue(
        "MD -9.62, 95% CI -12.47 to -6.76",
        "pooled MD (95%CI) of − 9.62 (−12.47, − 6.76)",
    )
    assert not _measurement_issue(
        "WMD: -12.12 mg/dL",
        "WMD: − 12.12 mg/ dL",
    )

    # Human neonate + preclinical review must not be misclassified as strictly preclinical
    mixed_packet = SourcePacket(
        title="Early-life vitamin D in neonates and animal gut models",
        abstract="We review maternal vitamin D deficiency in neonates alongside murine gut studies.",
        url="https://example.org",
    )
    assert not source_is_strictly_preclinical(mixed_packet)

    coq_aliases = extract_entity_aliases("Coenzyme-Q10", "Coenzyme Q10 (CoQ10) reduced migraine duration.")
    assert "coq10" in coq_aliases
    om3_aliases = extract_entity_aliases("Omega-3 Fatty Acids", "omega-3 supplementation improved MMSE.")
    assert "omega-3" in om3_aliases

    quote = "APS combination therapy reduced tumor weight."
    packet = SourcePacket(
        title="Preclinical tumor review",
        url="https://example.org",
        archive_sha256="a" * 64,
        body_markdown=quote,
        subject_scope="animal",
    )
    plan = DraftPlan(
        action="update_existing",
        target_entity="Astragalus",
        target_path="astragalus.md",
        study_type="Study",
        bullets=[
            ClaimBullet(
                text="In animal tumor models, Astragalus reduced tumor weight.",
                source_quote=quote,
                evidence_scope="animal",
                subsection="Anticancer",
            )
        ],
    )
    assert validate_draft_plan(plan, packet).valid

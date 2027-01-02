from __future__ import annotations

from wiki_research_publisher.models import ClaimBullet, DraftPlan, SourcePacket
from wiki_research_publisher.render import (
    apply_draft_plan,
    validate_rendered_markdown,
)


def test_apply_draft_plan_inserts_under_heading_and_reuses_existing_footnote() -> None:
    existing = (
        "---\n"
        "title: Turmeric\n"
        "tags:\n"
        "- Anti-Inflammatory\n"
        "---\n\n"
        "**Turmeric** is a rhizomatous spice.\n\n"
        "## Healing Properties\n\n"
        "### Anti-Inflammatory\n\n"
        "- Earlier finding on turmeric.[^1]\n\n"
        "[^1]: **Title:** [Earlier Paper](https://doi.org/10.1000/earlier)\n"
    )
    packet = SourcePacket(
        title="Curcumin Trial 2026",
        url="https://example.org/curc",
        doi="10.1000/curc.2026",
        journal="Nutrients",
        pub_date="2026-05-01",
        study_type="Human Study: Randomized Controlled Trial",
        authors=["Jane Doe", "John Roe"],
        archive_url="https://drive.proton.me/urls/ARCHIVE1",
    )
    plan = DraftPlan(
        action="update_existing",
        target_path="Natural Healing/Turmeric.md",
        target_entity="Turmeric",
        study_type="Human Study: Randomized Controlled Trial",
        tags=["Anti-Inflammatory", "Cardiovascular"],
        bullets=[
            ClaimBullet(
                text="Turmeric reduced CRP by 1.4 mg/L in adults.",
                source_quote="Turmeric reduced CRP by 1.4 mg/L in adults.",
                heading="## Healing Properties",
                subsection="Anti-Inflammatory",
            ),
            ClaimBullet(
                text="Turmeric improved flow-mediated dilation by 2.1%.",
                source_quote="Turmeric improved flow-mediated dilation by 2.1%.",
                heading="## Healing Properties",
                subsection="Cardiovascular Health",
            ),
        ],
    )

    rendered, fn_num, diff = apply_draft_plan(existing, plan, packet)
    assert fn_num == 2
    assert "### Cardiovascular Health" in rendered
    assert "- Turmeric reduced CRP by 1.4 mg/L in adults.[^2]" in rendered
    assert "[^2]: **Title:** [Curcumin Trial 2026](https://doi.org/10.1000/curc.2026)<br>" in rendered
    assert "**Copy:** [archive](https://drive.proton.me/urls/ARCHIVE1)" in rendered
    assert "- Cardiovascular" in rendered
    assert diff.startswith("--- a/Natural Healing/Turmeric.md")
    assert validate_rendered_markdown(rendered) == []

    # Applying a second bullet from the exact same DOI reuses footnote [^2] instead of creating [^3]
    plan2 = DraftPlan(
        action="update_existing",
        target_path="Natural Healing/Turmeric.md",
        target_entity="Turmeric",
        bullets=[
            ClaimBullet(
                text="Turmeric lowered systolic blood pressure by 3 mmHg.",
                source_quote="Turmeric lowered systolic blood pressure by 3 mmHg.",
                heading="## Healing Properties",
                subsection="Cardiovascular Health",
            )
        ],
    )
    rendered2, fn_num2, _ = apply_draft_plan(rendered, plan2, packet)
    assert fn_num2 == 2
    assert "[^3]:" not in rendered2
    assert validate_rendered_markdown(rendered2) == []


def test_validate_rendered_markdown_catches_stubs_and_internal_anchors() -> None:
    bad = (
        "---\ntitle: Bad\ntags:\n- A\n---\n\n"
        "## Healing Properties\n\n"
        "### Empty Section\n\n"
        "### Real Section\n\n"
        "- Claim citing [ref](#bb0010).[^9]\n"
    )
    errs = validate_rendered_markdown(bad)
    assert any("internal_anchor_link" in e for e in errs)
    assert any("undefined_footnotes:9" in e for e in errs)
    assert any("empty_heading_stub" in e for e in errs)


def test_render_footnote_omits_local_file_archive_urls() -> None:
    from wiki_research_publisher.render import render_footnote_block

    local_pkt = SourcePacket(
        title="Local Archive Paper",
        url="https://example.org/paper",
        doi="10.1000/local.1",
        archive_url="file:///home/user/archives/paper.html",
    )
    fn_local = render_footnote_block(1, local_pkt)
    assert "**Copy:**" not in fn_local
    assert "file://" not in fn_local
    assert not fn_local.endswith("<br>")

    public_pkt = SourcePacket(
        title="Public Archive Paper",
        url="https://example.org/paper",
        doi="10.1000/public.1",
        archive_url="https://drive.proton.me/urls/PUBLIC1",
    )
    fn_public = render_footnote_block(2, public_pkt)
    assert "**Copy:** [archive](https://drive.proton.me/urls/PUBLIC1)" in fn_public


def test_render_footnote_dedupes_reversed_author_names() -> None:
    from wiki_research_publisher.render import render_footnote_block

    pkt = SourcePacket(
        title="MDPI Photoprotection",
        url="https://www.mdpi.com/2072-6643/18/23/3994",
        doi="10.3390/nu18233994",
        authors=[
            "Eleni Andreou",
            "Niki Tertipi",
            "Vasiliki-Sofia Grech",
            "Andreou, Eleni",
            "Tertipi, Niki",
            "Grech, Vasiliki-Sofia",
            "Vasiliki Kefala",
        ],
    )
    fn = render_footnote_block(12, pkt)
    assert "**Author(s):** Eleni Andreou, Niki Tertipi, Vasiliki-Sofia Grech, Vasiliki Kefala" in fn
    assert "Andreou, Eleni" not in fn


def test_unterminated_page_diff_applies_byte_for_byte(tmp_path):
    import subprocess

    existing = "---\ntitle: Ginger\n---\n\n## Healing Properties\n\n### Nausea\n\n- First entry."
    packet = SourcePacket(title="Trial", url="https://example.org/paper", doi="10.1234/ginger")
    plan = DraftPlan(action="update_existing", target_path="ginger.md", target_entity="Ginger",
                     bullets=[ClaimBullet(text="Ginger reduced nausea.", source_quote="Ginger reduced nausea.",
                                          heading="## Healing Properties", subsection="Nausea")])
    rendered, _, diff = apply_draft_plan(existing, plan, packet)
    path = tmp_path / plan.target_path
    path.write_text(existing)
    subprocess.run(["git", "apply", "-"], cwd=tmp_path, input=diff, text=True, check=True)
    assert path.read_bytes() == rendered.encode()


def test_evidence_notes_are_visible_and_keep_doi():
    from wiki_research_publisher.render import render_footnote_block
    for coverage, note in (("abstract", "from the abstract"), ("limited", "could not be verified"), ("full", "")):
        packet = SourcePacket("Study", "https://example.org", doi="10.1000/paper", coverage=coverage)
        block = render_footnote_block(2, packet)
        assert ("Evidence note" in block) == bool(note)
        assert note in block and "https://doi.org/10.1000/paper" in block


def test_footnotes_do_not_fill_an_empty_heading():
    base = "---\ntitle: A\n---\n## Empty\n"
    footnote = "\n[^1]: Previous work\n"
    assert validate_rendered_markdown(base + footnote) == ["rendered:empty_heading_stub:## Empty"]
    assert validate_rendered_markdown(base + "## Next\nText." + footnote) == validate_rendered_markdown(base + footnote)

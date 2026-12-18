from dataclasses import replace

from wiki_research_publisher.models import ClaimBullet, DraftPlan, SourcePacket
from wiki_research_publisher.render import _insert_bullets_into_body
from wiki_research_publisher.validate import validate_draft_plan


def test_background_requires_verified_introduction_and_keeps_secondary_attribution():
    quote = "Earlier work reported that ginger reduced pain in mice [7]."
    packet = SourcePacket(title="Diet", url="https://example.org", coverage="full",
                          archive_sha256="f"*64, body_markdown="## Introduction "+quote)
    bullet = ClaimBullet(text="Ginger reduced pain in mice in earlier experiments.", source_quote=quote,
                         subsection="Pain in mice", claim_kind="background_fact", evidence_scope="review_summary")
    plan = DraftPlan(action="update_existing", target_path="ginger.md", target_entity="Ginger",
                     study_type="Review", bullets=[bullet])
    report = validate_draft_plan(plan, packet)
    assert report.valid, report.errors
    rendered = _insert_bullets_into_body("", [bullet], fn_num=4)
    assert "original study was not independently checked" in rendered
    assert "[^4]" in rendered and "[7]" not in rendered
    for case in (replace(packet, coverage="abstract"), replace(packet, archive_sha256=""),
                 replace(packet, body_markdown="## Introduction ## Results "+quote)):
        assert not validate_draft_plan(plan, case).valid
    for change in (dict(text="Earlier work reported that mint reduced pain."), dict(evidence_scope="human"),
                   dict(source_quote=quote[:-5]), dict(text="Ginger reduced pain in 33 mice.")):
        assert not validate_draft_plan(replace(plan, bullets=[replace(bullet, **change)]), packet).valid


def test_discussion_requires_explicit_prior_attribution():
    from wiki_research_publisher.validate import _background_context, _explicit_counts

    q = "Previous studies reported that ginger reduced pain in mice [4]."
    assert _background_context("## Discussion " + q, q)
    for bad in ("We confirmed earlier studies in mice [4].", "Ginger reduced pain in mice [4]."):
        assert not _background_context("## Discussion " + bad, bad)
    assert not _background_context("## Discussion ## References " + q, q)
    assert _explicit_counts("n = 12, assessed after 14 days.") == {"12"}
    assert _explicit_counts("12 healthy adult patients") == {"12"}
    assert not _explicit_counts("At 12 weeks, 40% of patients responded.")

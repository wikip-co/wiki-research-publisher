import json
import subprocess
from pathlib import Path

import pytest

from wiki_research_publisher import git_pr
from wiki_research_publisher.cli import main
from wiki_research_publisher.errors import GitPRError
from wiki_research_publisher.models import DraftPlan, SourcePacket
from wiki_research_publisher.validate import validate_draft_plan


def test_skip_receipt_without_github(tmp_path, monkeypatch):
    monkeypatch.setattr(git_pr.shutil, "which", lambda _: None)
    packet = tmp_path / "packet.json"
    plan = tmp_path / "plan.json"
    receipt = tmp_path / "receipt.json"
    monkeypatch.setenv("RESEARCH_PUBLISH_RECEIPT", str(receipt))
    packet.write_text(json.dumps({"title": "RETRACTED: Study", "url": "https://example.org"}))
    plan.write_text(json.dumps({"action": "skip", "skip_reason": "retracted"}))
    assert main(["publish", "--packet", str(packet), "--plan", str(plan), "--repo", str(tmp_path)]) == 0
    result = json.loads(receipt.read_text())
    assert result["skip_reason"] == "retracted"
    assert result["action"] == "skip" and not result["published"]
    assert "diff" not in result


def test_same_page_different_paper(monkeypatch):
    monkeypatch.setattr(git_pr.shutil, "which", lambda _: "gh")
    prs = [{"number": 45, "url": "example", "files": [{"path": "Vitamin E.md"}]}]
    monkeypatch.setattr(git_pr, "_run", lambda *a, **k: subprocess.CompletedProcess([], 0, json.dumps(prs)))
    found = git_pr.find_open_pr_duplicate(Path("."), ["10.1234/other"], target_path="Vitamin E.md")
    assert found and found["number"] == 45
    assert git_pr.find_open_pr_duplicate(Path("."), ["10.1234/other"], target_path="Aloe.md") is None
    monkeypatch.setattr(git_pr, "_run", lambda *a, **k: subprocess.CompletedProcess([], 1, ""))
    with pytest.raises(GitPRError):
        git_pr.find_open_pr_duplicate(Path("."), ["10.1234/other"], target_path="Vitamin E.md")


def test_retraction_is_a_hold():
    packet = SourcePacket(title="RETRACTED: study", url="https://example.org")
    plan = DraftPlan.from_dict({"action": "create_new"})
    assert "withdrawn_source_requires_review" in validate_draft_plan(plan, packet).errors


@pytest.mark.parametrize("text,expected", [
    ("The ratio was significantly lower (P = 0.0502).", True),
    ("The effect lost statistical significance (p < 0.05).", True),
    ("The ratio was not significantly lower (P = 0.0502).", False),
    ("The effect lost statistical significance (p = 0.07).", False),
])
def test_statistical_review(text, expected):
    from wiki_research_publisher.validate import _needs_statistical_review
    assert _needs_statistical_review(text) is expected


def test_animal_bullet_in_review_needs_visible_scope():
    packet = SourcePacket(title="Exosome review", url="https://example.org", study_type="Review")
    plan = DraftPlan.from_dict({"action": "update_existing", "target_entity": "Exosome",
                                "target_path": "exosome.md", "study_type": "Review",
                                "bullets": [{"text": "Exosome treatment reduced pain.",
                                             "source_quote": "Exosome treatment reduced pain.",
                                             "evidence_scope": "animal"}]})
    errors = validate_draft_plan(plan, packet).errors
    assert "bullet[0]:missing_animal_species_scope" in errors


@pytest.mark.parametrize("count,expected", [("10,874", True), ("10874", True), ("99,999", False)])
def test_sample_sizes_match_quote(count, expected):
    quote = "The analysis of ginger involved 10,874 patients."
    packet = SourcePacket(title="Ginger review", url="https://example.org", abstract=quote)
    plan = DraftPlan.from_dict({
        "action": "update_existing", "target_entity": "Ginger", "target_path": "ginger.md",
        "bullets": [{"text": f"The ginger review included {count} patients.",
                     "source_quote": quote, "subsection": "Pain"}],
    })
    assert validate_draft_plan(plan, packet).valid is expected


def test_scope_for_animal_meta_analysis():
    from wiki_research_publisher.validate import source_is_strictly_preclinical
    packet = SourcePacket(title="A meta-analysis", url="", study_type="Review", subject_scope="animal")
    assert source_is_strictly_preclinical(packet)


def test_parent_specific_and_above_standalone_reference():
    from wiki_research_publisher.render import _insert_bullets_into_body
    from wiki_research_publisher.models import ClaimBullet
    initial = "## First\n### Pain\nOld\n## Second\n### Pain\nOther\n\n[^2]\n\n[^1]: A\n[^2]: B"
    result = _insert_bullets_into_body(initial, [ClaimBullet("Test.", "", "## Second", "Pain")], fn_num=3)
    assert result.index("Other") < result.index("Test.") < result.index("[^2]")


def test_distill_student_uses_each_skill():
    from wiki_research_publisher.distill import evaluate_student
    class Fake:
        def complete_json(self, system, user):
            if "new rule" in system:
                return {"action": "skip", "skip_reason": "outside scope"}
            return {"action": "create_new"}
    case = {"packet": {"title": "Unrelated source"}, "expected": {"action": "skip"}}
    assert not evaluate_student(case, "old", Fake())
    assert evaluate_student(case, "old and new rule", Fake())


def test_numeric_change_and_advice_blocked():
    quote = "Omega-3 fatty acids showed no difference (RR 0.54)."
    pkt = SourcePacket(title="Results", url="", archive_sha256="abc", body_markdown=quote)
    plan = DraftPlan.from_dict({"action": "update_existing", "target_path": "omega.md", "target_entity": "Omega-3 Fatty Acids",
                               "bullets": [dict(text="Omega-3 fatty acids are first-line (RR 0.64).",
                                                source_quote=quote, subsection="Pain", evidence_scope="human")]})
    errors = validate_draft_plan(plan, pkt).errors
    assert "bullet[0]:unsupported_number" in errors and "bullet[0]:clinical_advice" in errors


def test_nested_methods_not_in_prompt():
    from wiki_research_publisher.prompts import build_bounded_source_packet
    packet = SourcePacket(title="title", url="", body_markdown="## Methods\n### Design\nexclude\n## Results\ninclude")
    body = build_bounded_source_packet(packet)["body_excerpt"]
    assert "include" in body and "exclude" not in body


def test_signed_magnitude_grade_and_evidence():
    from wiki_research_publisher.validate import normalize_draft_plan
    quote = "Ginger shortened hospital stays (MD −1.27 days)."
    grade = "Low certainty evidence for hospital stays."
    pkt = SourcePacket(title="Results", url="", archive_sha256="abc", body_markdown=quote+" "+grade)
    b = dict(text="Ginger shortened stays by 1.27 days (MD −1.27, low certainty).",
             source_quote=quote, certainty_quote=grade, subsection="Recovery", evidence_scope="human")
    def errors():
        plan = DraftPlan.from_dict({"action": "update_existing", "target_path": "ginger.md",
                                   "target_entity": "Ginger", "bullets": [b]})
        return validate_draft_plan(normalize_draft_plan(plan, pkt), pkt).errors
    assert not errors()
    b["text"] = b["text"].replace("−1.27", "1.27")
    assert "bullet[0]:unsupported_number" in errors()
    b["certainty_quote"] = "Low certainty for another outcome."
    assert "bullet[0]:ungrounded_certainty_quote" in errors()


def test_changed_diff_stops_before_git_write(tmp_path):
    from wiki_research_publisher.pipeline import run_publish
    from wiki_research_publisher.errors import PlanValidationError
    quote = "Ginger supplementation reduced nausea."
    pkt = SourcePacket(title="Results", url="", abstract=quote)
    plan = {"action": "create_new", "target_path": "ginger.md", "target_entity": "Ginger",
            "bullets": [dict(text=quote, source_quote=quote, subsection="Nausea")]}
    with pytest.raises(PlanValidationError, match="diff changed"):
        run_publish(pkt, repo_root=tmp_path, precomputed_plan=plan,
                    push_and_pr=False, expected_diff_sha256="0"*64)


@pytest.mark.parametrize("effect,valid", [("−1.23", True), ("1.23", False), ("−2.33", False)])
def test_signed_pdf_effect_and_type_two_abbreviation(effect, valid):
    source = "Ginger reduced the ﬁbrosis score by a mean difference of –1.23 points in T2DM."
    pkt = SourcePacket(title="Results", url="", archive_sha256="abc", body_markdown=source)
    plan = DraftPlan.from_dict({"action": "update_existing", "target_path": "ginger.md", "target_entity": "Ginger",
        "bullets": [dict(text=f"Ginger reduced fibrosis in type 2 diabetes (MD {effect} points).",
                         source_quote=source.replace("ﬁ", "fi"), subsection="Fibrosis", evidence_scope="human")]})
    assert validate_draft_plan(plan, pkt).valid is valid


@pytest.mark.parametrize("body,effect,valid", [(True, "−1.23", True), (True, "1.23", False), (False, "−1.23", False)])
def test_only_archive_body_and_correct_sign_count(body, effect, valid):
    quote = "Ginger reduced fibrosis by a mean difference of − 1.23 points."
    pkt = SourcePacket(title="Results", url="", archive_sha256="abc", abstract=quote,
                       body_markdown=quote if body else "An unrelated paper.")
    plan = DraftPlan.from_dict({"action": "update_existing", "target_path": "ginger.md", "target_entity": "Ginger",
        "bullets": [dict(text=f"Ginger reduced fibrosis (MD {effect} points).", source_quote=quote,
                         subsection="Fibrosis", evidence_scope="human")]})
    assert validate_draft_plan(plan, pkt).valid is valid


def test_focused_windows_keep_gaps_and_late_discussion(monkeypatch):
    from wiki_research_publisher.prompts import build_bounded_source_packet
    body = "Summary " + "a " * 12000 + "Results signal " + "b " * 32000 + "Limitations References " + "c " * 5000
    packet = SourcePacket(title="Long article", url="", archive_sha256="abc", body_markdown=body)
    monkeypatch.delenv("RESEARCH_FOCUSED_EXCERPTS", raising=False)
    assert "Limitations" not in build_bounded_source_packet(packet, max_body_chars=75000)["body_excerpt"]
    monkeypatch.setenv("RESEARCH_FOCUSED_EXCERPTS", "1")
    excerpt = build_bounded_source_packet(packet, max_body_chars=75000)["body_excerpt"]
    assert len(excerpt) < 28000 and excerpt.count("[excerpt gap]") == 2
    assert all(s in excerpt for s in ("Summary", "Results signal", "Limitations"))
    assert len(build_bounded_source_packet(packet, max_body_chars=100)["body_excerpt"]) < 120


@pytest.mark.parametrize("estimate,expected", [
    ("MD −4.6 mg/dL", ""),
    ("MD −4.6", "missing_measurement_unit"),
    ("MD −4.6 mmol/L", "unsupported_measurement_unit"),
    ("SMD −4.6", ""),
])
def test_raw_difference_units(estimate, expected):
    from wiki_research_publisher.validate import _measurement_issue
    assert _measurement_issue(f"Glucose ({estimate}, 95% CI [−6, −3], I² = 45%).",
                              "Glucose MD −4.6 mg/dL in adults.") == expected


def test_repeated_limits_and_rounded_p_are_reviewed():
    quotes = ["Evidence for ginger was limited.", "Further research on ginger is needed.",
              "Ginger lowered the score (p = 0.000)."]
    packet = SourcePacket(title="Trial", url="", archive_sha256="abc", body_markdown=" ".join(quotes))
    def errors(items):
        plan = DraftPlan.from_dict({"action": "update_existing", "target_path": "ginger.md", "target_entity": "Ginger",
            "bullets": [dict(text=t, source_quote=t, subsection="Pain", evidence_scope="human") for t in items]})
        return validate_draft_plan(plan, packet).errors
    assert not errors(quotes[:1])
    assert "bullet[0]:repeated_caveats_without_results" in errors(quotes[:2])
    assert "bullet[0]:rounded_zero_p_value" in errors(quotes[2:])


def test_formulation_and_cell_scope_must_survive_paraphrase():
    quote = "Nanocurcumin had no effect on cultured cells."
    def check(text, scope):
        packet = SourcePacket(title="Nanocurcumin study", url="", archive_sha256="abc",
                              body_markdown=quote, subject_scope=scope)
        plan = DraftPlan.from_dict({"action": "update_existing", "target_path": "curcumin.md",
            "target_entity": "Curcumin", "bullets": [dict(text=text, source_quote=quote,
            subsection="Growth", evidence_scope=scope)]})
        return validate_draft_plan(plan, packet).errors
    assert not check(quote, "cell")
    assert "bullet[0]:missing_cell_scope" in check("Nanocurcumin had no effect on growth.", "cell")
    assert "bullet[0]:missing_formulation" in check("Curcumin had no effect on cultured cells.", "cell")


def test_archive_normalization_keeps_caveats_and_does_not_relabel_human_claims():
    from wiki_research_publisher.validate import normalize_draft_plan
    body = "Ginger improved the score in mice. Mortality was unchanged."
    pkt = SourcePacket(title="Ginger in mice", url="", archive_sha256="abc", body_markdown=body, subject_scope="animal")
    plan = DraftPlan.from_dict({"action": "update_existing", "target_path": "ginger.md", "target_entity": "Ginger",
        "bullets": [dict(text="Ginger improved the score in patients.", source_quote=body, evidence_scope="human"),
                    dict(text="Mortality was unchanged.", source_quote="Mortality was unchanged.", evidence_scope="animal"),
                    dict(text="Ginger results in mice may reflect publication bias.", source_quote=body, evidence_scope="animal")]})
    normalized = normalize_draft_plan(plan, pkt)
    assert len(normalized.bullets) == 3
    assert normalized.bullets[0].evidence_scope == "human"
    errors = validate_draft_plan(normalized, pkt).errors
    assert "bullet[0]:human_claim_from_animal_evidence" in errors
    assert "bullet[1]:missing_entity_mention" in errors


@pytest.mark.parametrize("text,issue", [
    ("MD: −853.1 mg/dL, 95% CI: −3581.93 to 1875.73; p < 0.001", True),
    ("SMD = −2.22, 95% CI [−3.09, −1.35], p = 0.06", True),
    ("RR = 0.54; 95% CI, 0.12 to 2.42; P = 0.42", False),
    ("OR 0.64, 95% CI 0.56–1.23, p = 0.02", True),
    ("HR 1.75, 95% CI 1.0–2.74, p = 0.047", False),
    ("MD −4.0, 95% CI −8.0 to 1.0; I²=87%, p < 0.001", False),
    ("SMD −0.34, 95% CI −0.57 to −0.18; P<0.05", False),
])
def test_interval_and_p_must_refer_to_the_same_result(text, issue):
    from wiki_research_publisher.validate import _needs_statistical_review
    assert _needs_statistical_review(text) is issue


@pytest.mark.parametrize("detail,valid", [("type 2 diabetes", True), ("type 1 diabetes", False),
                                          ("type 2 diabetes for 2 days", False), ("COVID-19", False)])
def test_verified_disease_identifier_is_not_a_measurement(detail, valid):
    quote = "Ginger reduced nausea compared with placebo."
    pkt = SourcePacket(title="Ginger trial", url="", archive_sha256="abc",
                       body_markdown="Participants had type 2 diabetes. " + quote)
    plan = DraftPlan.from_dict({"action": "update_existing", "target_path": "ginger.md", "target_entity": "Ginger",
        "bullets": [dict(text=f"Ginger reduced nausea in adults with {detail}.",
                         source_quote=quote, subsection="Nausea", evidence_scope="human")]})
    assert validate_draft_plan(plan, pkt).valid is valid

from __future__ import annotations

import json
from pathlib import Path

from wiki_research_publisher.cli import main


def test_cli_validate_plan_accepts_scholar_scraper_envelope(tmp_path: Path, capsys) -> None:
    packet_file = tmp_path / "packet.json"
    packet_file.write_text(
        json.dumps(
            {
                "ok": True,
                "result": {
                    "title": "Quercetin Lowers Blood Pressure in Adults",
                    "url": "https://example.org/quercetin",
                    "study_type": "Human Study: Randomized Controlled Trial",
                    "abstract": "Quercetin supplementation at 500 mg/day lowered systolic blood pressure by 3.6 mmHg in adults.",
                },
            }
        ),
        encoding="utf-8",
    )
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(
        json.dumps(
            {
                "action": "update_existing",
                "target_path": "Natural Healing/Quercetin.md",
                "target_entity": "Quercetin",
                "study_type": "Human Study: Randomized Controlled Trial",
                "bullets": [
                    {
                        "text": "Quercetin supplementation at 500 mg/day lowered systolic blood pressure by 3.6 mmHg in adults.",
                        "source_quote": "Quercetin supplementation at 500 mg/day lowered systolic blood pressure by 3.6 mmHg in adults.",
                        "heading": "## Healing Properties",
                        "subsection": "Blood Pressure",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    code = main(["validate-plan", "--packet", str(packet_file), "--plan", str(plan_file), "--compact"])
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["ok"] is True
    assert payload["result"]["validation"]["valid"] is True

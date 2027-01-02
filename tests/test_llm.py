from __future__ import annotations

import fcntl
import io
import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from wiki_research_publisher.config import PublisherConfig
from wiki_research_publisher.errors import LLMError, ModelBusyError
from wiki_research_publisher.llm import (
    AgentCLIClient,
    OpenAICompatibleClient,
    extract_json_object,
    salvage_truncated_draft_json,
)


def test_extract_json_handles_fences_and_preamble() -> None:
    raw = 'Here is the plan:\n```json\n{"action": "skip", "skip_reason": "off topic"}\n```'
    assert extract_json_object(raw) == {"action": "skip", "skip_reason": "off topic"}


def test_salvage_truncated_draft_json_recovers_complete_bullets() -> None:
    truncated = (
        '{"action": "update_existing", "target_path": "Natural Healing/Honey.md", '
        '"target_entity": "Honey", "study_type": "Review", "bullets": ['
        '{"text": "Honey reduced cough frequency in children.", "source_quote": "Honey reduced cough frequency in children."},'
        '{"text": "Incomplete truncated bull'
    )
    salvaged = salvage_truncated_draft_json(truncated)
    assert salvaged is not None
    assert salvaged["action"] == "update_existing"
    assert len(salvaged["bullets"]) == 1
    assert salvaged["_salvaged_truncated_json"] is True
    # Also invoked seamlessly by extract_json_object
    assert extract_json_object(truncated)["bullets"][0]["text"].startswith("Honey reduced")


def test_openai_client_respects_busy_lock_and_parses_reasoning_fallback(tmp_path: Path) -> None:
    lock_file = tmp_path / "model.lock"
    cfg = PublisherConfig(model_lock_path=lock_file)
    client = OpenAICompatibleClient(cfg)

    with lock_file.open("a+") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(ModelBusyError):
            client.complete_json("sys", "user")
        fcntl.flock(held.fileno(), fcntl.LOCK_UN)

    response_payload = json.dumps(
        {
            "choices": [
                {
                    "message": {
                        "content": "",
                        "reasoning_content": '{"action": "skip", "skip_reason": "ok"}',
                    }
                }
            ]
        }
    ).encode("utf-8")

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    with patch("wiki_research_publisher.llm.urlopen", return_value=_FakeResp(response_payload)):
        out = client.complete_json("sys", "user")
    assert out["action"] == "skip"


def test_extract_json_raises_on_unparseable() -> None:
    with pytest.raises(LLMError):
        extract_json_object("definitely not json at all")


def test_agent_cli_freehand_passes_stdin_effort_and_falls_back_binary() -> None:
    cfg = PublisherConfig(freehand_bin="freehand-local", freehand_effort="medium")
    client = AgentCLIClient("freehand", cfg)
    fake_proc = subprocess.CompletedProcess(
        ["freehand"], 0, '{"action": "skip", "skip_reason": "test"}', ""
    )

    def fake_which(name: str) -> str | None:
        return "/usr/local/bin/freehand" if name == "freehand" else None

    with (
        patch("shutil.which", side_effect=fake_which),
        patch("subprocess.run", return_value=fake_proc) as mock_run,
    ):
        out = client.complete_json("sys prompt", "user prompt")

    assert out == {"action": "skip", "skip_reason": "test"}
    cmd = mock_run.call_args.args[0]
    assert cmd == ["/usr/local/bin/freehand", "--effort", "medium", "-p", "-"]
    assert "sys prompt" in mock_run.call_args.kwargs["input"]
    assert "user prompt" in mock_run.call_args.kwargs["input"]


def test_openai_client_retries_once_without_response_format_on_grammar_500() -> None:
    from urllib.error import HTTPError

    cfg = PublisherConfig()
    client = OpenAICompatibleClient(cfg)
    sent_payloads: list[dict] = []

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=None):
        payload = json.loads(req.data.decode("utf-8"))
        sent_payloads.append(payload)
        if len(sent_payloads) == 1:
            raise HTTPError(
                req.full_url,
                500,
                "Internal Server Error",
                hdrs=None,
                fp=io.BytesIO(b'{"error":{"message":"Unexpected empty grammar stack after accepting piece"}}'),
            )
        return _FakeResp(
            json.dumps({"choices": [{"message": {"content": '{"action": "skip", "skip_reason": "recovered"}'}}]}).encode(
                "utf-8"
            )
        )

    with patch("wiki_research_publisher.llm.urlopen", side_effect=fake_urlopen):
        out = client.complete_json("sys", "user")

    assert out == {"action": "skip", "skip_reason": "recovered"}
    assert len(sent_payloads) == 2
    assert "response_format" in sent_payloads[0]
    assert "response_format" not in sent_payloads[1]


def test_openai_client_does_not_retry_non_grammar_500() -> None:
    from urllib.error import HTTPError

    cfg = PublisherConfig()
    client = OpenAICompatibleClient(cfg)
    calls = 0

    def fake_urlopen(req, timeout=None):
        nonlocal calls
        calls += 1
        raise HTTPError(
            req.full_url,
            500,
            "Internal Server Error",
            hdrs=None,
            fp=io.BytesIO(b'{"error":{"message":"out of memory"}}'),
        )

    with patch("wiki_research_publisher.llm.urlopen", side_effect=fake_urlopen), pytest.raises(LLMError):
        client.complete_json("sys", "user")
    assert calls == 1

"""LLM clients (OpenAI-compatible local/remote + frontier agent CLIs) and truncated-JSON salvage."""

from __future__ import annotations

import contextlib
import fcntl
import json
import re
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Protocol
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .config import PublisherConfig
from .errors import LLMError, ModelBusyError


class JSONLLMClient(Protocol):
    def complete_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]: ...


_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from LLM output, tolerating markdown fences or preamble text."""
    text = (raw_text or "").strip()
    if not text:
        raise LLMError("LLM returned empty response")

    # 1. Direct parse
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    # 2. Markdown code fence
    for match in _FENCE_RE.finditer(text):
        try:
            obj = json.loads(match.group(1).strip())
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue

    # 3. Raw decode from first '{'
    decoder = json.JSONDecoder()
    for idx, ch in enumerate(text):
        if ch == "{":
            try:
                obj, _ = decoder.raw_decode(text[idx:])
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                break

    # 4. Deterministic salvage for truncated draft-plan JSON
    salvaged = salvage_truncated_draft_json(text)
    if salvaged is not None:
        return salvaged

    raise LLMError(f"Could not parse JSON object from LLM output: {text[:300]}")


def salvage_truncated_draft_json(raw_text: str) -> dict[str, Any] | None:
    """Deterministically salvage complete header fields and complete bullets from truncated JSON."""
    start = raw_text.find("{")
    if start < 0:
        return None
    snippet = raw_text[start:]

    bullets_match = re.search(r'"bullets"\s*:\s*\[', snippet)
    if not bullets_match:
        return None

    prefix = snippet[: bullets_match.start()].rstrip().rstrip(",")
    try:
        header = json.loads(prefix + "}")
    except json.JSONDecodeError:
        return None
    if not isinstance(header, dict) or "action" not in header:
        return None

    decoder = json.JSONDecoder()
    rest = snippet[bullets_match.end() :]
    pos = 0
    bullets: list[dict[str, Any]] = []
    while pos < len(rest):
        next_obj = rest.find("{", pos)
        if next_obj < 0:
            break
        try:
            item, end_idx = decoder.raw_decode(rest, next_obj)
        except json.JSONDecodeError:
            break
        if isinstance(item, dict) and item.get("text") and item.get("source_quote"):
            bullets.append(item)
        pos = end_idx

    if not bullets:
        return None
    header["bullets"] = bullets
    header["_salvaged_truncated_json"] = True
    return header


@contextlib.contextmanager
def _optional_model_lock(lock_path: Path | None) -> Iterator[None]:
    if lock_path is None:
        yield
        return
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ModelBusyError(f"Local LLM server lock is busy: {lock_path}") from exc
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class OpenAICompatibleClient:
    """OpenAI-compatible /v1/chat/completions client (llama.cpp, vLLM, Ollama, OpenAI)."""

    def __init__(self, config: PublisherConfig) -> None:
        self.config = config

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        endpoint = f"{self.config.llm_base_url.rstrip('/')}/chat/completions"
        payload: dict[str, Any] = {
            "model": self.config.llm_model,
            "temperature": 0,
            "max_tokens": self.config.llm_max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if self.config.disable_thinking:
            payload["chat_template_kwargs"] = {"enable_thinking": False}

        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.config.llm_api_key:
            headers["Authorization"] = f"Bearer {self.config.llm_api_key}"

        body = json.dumps(payload).encode("utf-8")
        with _optional_model_lock(self.config.model_lock_path):
            try:
                req = Request(endpoint, data=body, headers=headers, method="POST")
                with urlopen(req, timeout=self.config.llm_timeout_seconds) as resp:
                    raw = json.loads(resp.read(16 * 1024 * 1024).decode("utf-8", errors="replace"))
            except HTTPError as exc:
                err_body = ""
                with contextlib.suppress(Exception):
                    err_body = exc.read(4096).decode("utf-8", errors="replace")
                # llama.cpp speculative decoding can crash its JSON grammar stack with HTTP 500;
                # retry once without response_format and parse strictly via extract_json_object().
                if (
                    exc.code == 500
                    and "response_format" in payload
                    and ("grammar" in err_body.lower() or not err_body.strip())
                ):
                    retry_payload = {k: v for k, v in payload.items() if k != "response_format"}
                    retry_body = json.dumps(retry_payload).encode("utf-8")
                    try:
                        req2 = Request(endpoint, data=retry_body, headers=headers, method="POST")
                        with urlopen(req2, timeout=self.config.llm_timeout_seconds) as resp2:
                            raw = json.loads(resp2.read(16 * 1024 * 1024).decode("utf-8", errors="replace"))
                    except Exception as exc2:
                        raise LLMError(f"LLM completion request failed ({endpoint}): {exc2}") from exc2
                else:
                    raise LLMError(f"LLM completion request failed ({endpoint}): {exc}") from exc
            except Exception as exc:
                raise LLMError(f"LLM completion request failed ({endpoint}): {exc}") from exc

        choices = raw.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise LLMError("LLM response missing choices")
        msg = choices[0].get("message") or {}
        content = str(msg.get("content") or "").strip()
        if not content:
            content = str(msg.get("reasoning_content") or "").strip()
        return extract_json_object(content)


class AgentCLIClient:
    """Run an agent CLI (codex, claude, grok, agy, freehand) in non-interactive JSON planning mode."""

    SUPPORTED = frozenset({"codex", "claude", "grok", "agy", "freehand"})

    def __init__(self, backend: str, config: PublisherConfig) -> None:
        normalized = backend.strip().lower()
        if normalized not in self.SUPPORTED:
            raise LLMError(f"Unsupported agent CLI backend {backend!r}")
        self.backend = normalized
        self.config = config

    def _binary(self) -> str:
        name = getattr(self.config, f"{self.backend}_bin")
        resolved = shutil.which(name)
        if not resolved and self.backend == "freehand" and name == "freehand-local":
            resolved = shutil.which("freehand")
        if not resolved:
            raise LLMError(f"{self.backend} CLI not found on PATH ({name!r})")
        return resolved

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        binary = self._binary()
        combined = f"{system_prompt}\n\n---\n\n{user_prompt}\n\nRespond with a single valid JSON object only."
        if self.backend == "codex":
            cmd = [binary, "exec", "--sandbox", "read-only", "-"]
        elif self.backend == "claude":
            cmd = [binary, "-p", "--output-format", "text"]
        elif self.backend == "freehand":
            cmd = [binary]
            if self.config.freehand_effort:
                cmd.extend(["--effort", self.config.freehand_effort])
            cmd.extend(["-p", "-"])
        elif self.backend == "grok":
            cmd = [binary, "-p", combined]
        else:  # agy
            cmd = [binary, "-p", combined]

        stdin_text = combined if self.backend in {"codex", "claude", "freehand"} else None
        lock_path = self.config.model_lock_path if self.backend == "freehand" else None
        with _optional_model_lock(lock_path):
            proc = subprocess.run(
                cmd,
                input=stdin_text,
                capture_output=True,
                text=True,
                timeout=self.config.llm_timeout_seconds,
                check=False,
            )
        if proc.returncode != 0:
            raise LLMError(f"{self.backend} CLI failed (exit {proc.returncode}): {(proc.stderr or proc.stdout)[:400]}")
        return extract_json_object(proc.stdout)

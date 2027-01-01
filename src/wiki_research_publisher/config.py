from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigurationError


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def parse_dotenv_text(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        normalized_key = key.strip()
        if normalized_key:
            values[normalized_key] = _strip_quotes(value.strip())
    return values


@dataclass(frozen=True, slots=True)
class PublisherConfig:
    llm_base_url: str = "http://127.0.0.1:8080/v1"
    llm_model: str = "qwen3-27b"
    llm_api_key: str = ""
    llm_timeout_seconds: float = 300.0
    llm_max_tokens: int = 4096
    disable_thinking: bool = True
    model_lock_path: Path | None = None
    policy_path: Path | None = None
    skill_path: Path | None = None
    codex_bin: str = "codex"
    claude_bin: str = "claude"
    grok_bin: str = "grok"
    agy_bin: str = "agy"
    freehand_bin: str = "freehand-local"
    freehand_effort: str = ""
    trusted_reviewers: tuple[str, ...] = ()

    @classmethod
    def from_env(
        cls,
        *,
        env_file: str | Path | None = None,
        environ: Mapping[str, str] | None = None,
        load_cwd_dotenv: bool = True,
    ) -> PublisherConfig:
        merged: dict[str, str] = {}
        if env_file is not None:
            path = Path(env_file).expanduser()
            if not path.is_file():
                raise ConfigurationError(f"Environment file not found: {path}")
            merged.update(parse_dotenv_text(path.read_text(encoding="utf-8")))
        elif load_cwd_dotenv:
            cwd_env = Path.cwd() / ".env"
            if cwd_env.is_file():
                merged.update(parse_dotenv_text(cwd_env.read_text(encoding="utf-8")))

        source = environ if environ is not None else os.environ
        merged.update(source)

        lock_raw = merged.get("PUBLISHER_MODEL_LOCK", "").strip()
        policy_raw = merged.get("PUBLISHER_POLICY_PATH", "").strip()
        skill_raw = merged.get("PUBLISHER_SKILL_PATH", "").strip()
        reviewers_raw = merged.get("PUBLISHER_TRUSTED_REVIEWERS", "").strip()
        trusted_reviewers = tuple(
            r.strip() for r in reviewers_raw.split(",") if r.strip()
        )

        return cls(
            llm_base_url=(merged.get("LOCAL_LLM_BASE_URL", "").strip() or "http://127.0.0.1:8080/v1").rstrip("/"),
            llm_model=merged.get("LOCAL_LLM_MODEL", "").strip() or "qwen3-27b",
            llm_api_key=merged.get("LOCAL_LLM_API_KEY", "").strip(),
            llm_timeout_seconds=float(merged.get("LOCAL_LLM_TIMEOUT_SECONDS", "300") or 300),
            llm_max_tokens=int(merged.get("LOCAL_LLM_MAX_TOKENS", "4096") or 4096),
            model_lock_path=Path(lock_raw).expanduser() if lock_raw else None,
            policy_path=Path(policy_raw).expanduser() if policy_raw else None,
            skill_path=Path(skill_raw).expanduser() if skill_raw else None,
            codex_bin=merged.get("CODEX_BIN", "").strip() or "codex",
            claude_bin=merged.get("CLAUDE_BIN", "").strip() or "claude",
            grok_bin=merged.get("GROK_BIN", "").strip() or "grok",
            agy_bin=merged.get("AGY_BIN", "").strip() or "agy",
            freehand_bin=merged.get("FREEHAND_BIN", "").strip() or "freehand-local",
            freehand_effort=merged.get("FREEHAND_EFFORT", "").strip(),
            trusted_reviewers=trusted_reviewers,
        )

from __future__ import annotations

from typing import Any


class PublisherError(Exception):
    code: str = "publisher_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code
        self.details = details or {}


class ConfigurationError(PublisherError):
    code = "configuration_error"


class ModelBusyError(PublisherError):
    code = "model_busy"


class LLMError(PublisherError):
    code = "llm_error"


class PlanValidationError(PublisherError):
    code = "plan_validation_error"


class RenderError(PublisherError):
    code = "render_error"


class GitPRError(PublisherError):
    code = "git_pr_error"

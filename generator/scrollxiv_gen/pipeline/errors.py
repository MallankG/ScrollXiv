"""Everything that can stop a run, each with a message a person can act on."""

from __future__ import annotations

from datetime import datetime


class PipelineError(Exception):
    """Base class. The message is shown to the user as it is."""


class ConfigError(PipelineError):
    """Something is missing or wrong in the settings."""


class FetchError(PipelineError):
    """The paper could not be read at all. `temporary`: it may work later."""

    def __init__(self, message: str, temporary: bool = False) -> None:
        self.temporary = temporary
        super().__init__(message)


class ModelError(PipelineError):
    """Every allowed model failed for a reason other than its free limit."""


class QuotaExhausted(PipelineError):
    """All free models for a task are used up. Nothing is ever sent to a paid route instead."""

    def __init__(self, retry_at: datetime, task: str = "") -> None:
        self.retry_at = retry_at
        self.task = task
        what = f" for '{task}'" if task else ""
        super().__init__(f"The free model limit{what} is used up until {retry_at:%Y-%m-%d %H:%M} UTC.")


class NeedsHuman(PipelineError):
    """The facts could not be confirmed after the allowed rewrites."""

    def __init__(self, reasons: list[str]) -> None:
        self.reasons = reasons
        super().__init__("A person needs to look at this script: " + "; ".join(reasons[:6]))


class ApiError(PipelineError):
    """The ScrollXiv worker refused a request or could not be reached."""

    def __init__(self, message: str, status: int | None = None) -> None:
        self.status = status
        super().__init__(message)


class LeaseLost(PipelineError):
    """Another computer owns this job now, so the result must not be sent."""

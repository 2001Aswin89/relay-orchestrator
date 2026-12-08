"""Step outcomes shared by handlers and the executor."""

from dataclasses import dataclass, field
from typing import Any


class StepError(Exception):
    """A step failed. `retryable` marks transient errors (timeouts, 5xx, 429)."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "retryable": self.retryable}


@dataclass
class Success:
    output: Any
    tokens_prompt: int | None = None
    tokens_completion: int | None = None
    ai_attempts: list[Any] | None = None


@dataclass
class DelaySignal:
    seconds: float


@dataclass
class ApprovalSignal:
    message: str


@dataclass
class StepCall:
    """What a handler receives."""

    run_id: str
    node: dict[str, Any]
    params: dict[str, Any]
    idempotency_key: str | None
    extra: dict[str, Any] = field(default_factory=dict)

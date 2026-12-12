"""AI adapter interface. Adapters return raw text plus token usage; the `ai`
step handler parses and validates it."""

from dataclasses import dataclass
from typing import Protocol


@dataclass
class AIResponse:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class AIAdapter(Protocol):
    name: str

    def complete(self, messages: list[dict[str, str]]) -> AIResponse:
        """Raises relay.engine.errors.StepError: retryable for timeouts, connection
        errors, 429 and 5xx; permanent otherwise."""
        ...

"""One adapter for every OpenAI-compatible provider (Gemini, Groq, Ollama).
JSON mode, temperature 0, explicit timeout. The API key is never logged or
returned in errors."""

import httpx

from relay.adapters.ai.base import AIResponse
from relay.engine.errors import StepError


class OpenAICompatibleAdapter:
    name = "openai_compatible"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float,
        transport: httpx.BaseTransport | None = None,
    ):
        if not model:
            raise ValueError("AI_MODEL must be set for the openai_compatible provider")
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self._key = api_key
        self.client = httpx.Client(timeout=timeout, transport=transport)

    def complete(self, messages: list[dict[str, str]]) -> AIResponse:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        try:
            response = self.client.post(self.url, json=payload, headers=headers)
        except httpx.TimeoutException:
            raise StepError("ai_timeout", "model call timed out", retryable=True) from None
        except httpx.TransportError as exc:
            raise StepError(
                "ai_connection_error", f"model call failed: {type(exc).__name__}", retryable=True
            ) from None
        status = response.status_code
        if status == 429 or status >= 500:
            raise StepError(
                "ai_provider_unavailable", f"model provider returned {status}", retryable=True
            )
        if status >= 400:
            raise StepError(
                "ai_provider_error", f"model provider returned {status}: {_brief(response)}"
            )
        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError):
            raise StepError(
                "ai_provider_error", "model provider returned an unexpected body"
            ) from None
        usage = data.get("usage") or {}
        return AIResponse(
            text=text,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
        )


def _brief(response: httpx.Response) -> str:
    try:
        err = response.json()
        if isinstance(err, list) and err:
            err = err[0]
        message = (err.get("error") or {}).get("message", "") if isinstance(err, dict) else ""
    except ValueError:
        message = ""
    return str(message)[:200]

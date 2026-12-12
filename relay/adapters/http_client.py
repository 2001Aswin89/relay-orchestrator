"""Shared outbound HTTP client: explicit timeouts, URL rewrites (P1),
Idempotency-Key header, and error classification."""

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import httpx

from relay.config import get_settings
from relay.engine.errors import StepError


@dataclass
class HttpResult:
    status: int
    body: Any
    headers: dict[str, str]

    @property
    def replayed(self) -> bool:
        return self.headers.get("x-mockworld-replayed") == "true"


def rewrite_url(url: str, rewrites: list[tuple[str, str]]) -> str:
    for src, dst in rewrites:
        if url.startswith(src):
            return dst + url[len(src) :]
    return url


def _parse(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return response.text


def _error_text(body: Any) -> str:
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return str(body["error"].get("message", ""))[:300]
    return str(body)[:300]


class HttpClient:
    def __init__(
        self,
        timeout: float,
        rewrites: list[tuple[str, str]] | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        self.rewrites = rewrites or []
        self.client = httpx.Client(timeout=timeout, follow_redirects=False, transport=transport)

    def request(
        self,
        method: str,
        url: str,
        *,
        json: Any = None,
        headers: dict[str, str] | None = None,
        idempotency_key: str | None = None,
    ) -> HttpResult:
        """Sends the request. Raises StepError: retryable for timeouts, connection
        errors, 5xx and 429; permanent for other 4xx. 2xx/3xx are returned."""
        send_headers = {str(k): str(v) for k, v in (headers or {}).items()}
        if idempotency_key:
            send_headers["Idempotency-Key"] = idempotency_key
        target = rewrite_url(url, self.rewrites)
        try:
            response = self.client.request(method, target, json=json, headers=send_headers)
        except httpx.TimeoutException:
            raise StepError("http_timeout", f"{method} {url} timed out", retryable=True) from None
        except httpx.TransportError as exc:
            raise StepError(
                "http_connection_error",
                f"{method} {url} failed: {type(exc).__name__}",
                retryable=True,
            ) from None
        except httpx.InvalidURL:
            raise StepError("invalid_url", f"invalid URL {url!r}") from None
        body = _parse(response)
        status = response.status_code
        if status == 429 or status >= 500:
            raise StepError(
                "http_transient_error",
                f"{method} {url} returned {status}: {_error_text(body)}",
                retryable=True,
                details={"status": status},
            )
        if status >= 400:
            raise StepError(
                "http_client_error",
                f"{method} {url} returned {status}: {_error_text(body)}",
                details={"status": status, "body": body},
            )
        return HttpResult(status=status, body=body, headers=dict(response.headers))


@lru_cache
def get_http_client() -> HttpClient:
    settings = get_settings()
    return HttpClient(settings.http_timeout_seconds, settings.url_rewrite_pairs)

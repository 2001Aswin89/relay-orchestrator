"""Bearer-token auth for platform routes (webhooks use X-Relay-Secret instead)."""

import hmac

from fastapi import Request

from relay.config import get_settings
from relay.errors import ApiError


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def require_token(request: Request) -> None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    expected = get_settings().relay_api_token.get_secret_value()
    if scheme.lower() != "bearer" or not token or not constant_time_equals(token.strip(), expected):
        raise ApiError(401, "unauthorized", "missing or invalid bearer token")

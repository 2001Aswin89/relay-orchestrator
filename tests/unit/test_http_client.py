import httpx
import pytest

from relay.adapters.http_client import HttpClient, rewrite_url
from relay.engine.errors import StepError


def client_returning(status=200, body=None, exc=None, seen=None):
    def handler(request: httpx.Request):
        if seen is not None:
            seen.append(request)
        if exc:
            raise exc
        return httpx.Response(status, json=body if body is not None else {"ok": True})

    rewrites = [("http://localhost:9210", "http://mockworld:9210")]
    return HttpClient(1, rewrites, transport=httpx.MockTransport(handler))


def test_rewrite_url():
    pairs = [("http://localhost:9210", "http://mockworld:9210")]
    assert rewrite_url("http://localhost:9210/orders/x", pairs) == "http://mockworld:9210/orders/x"
    assert rewrite_url("http://example.com/a", pairs) == "http://example.com/a"


def test_success_sends_key_and_rewrites():
    seen = []
    result = client_returning(201, {"id": 1}, seen=seen).request(
        "POST", "http://localhost:9210/shipments", json={"a": 1}, idempotency_key="k1"
    )
    assert result.status == 201 and result.body == {"id": 1}
    assert str(seen[0].url) == "http://mockworld:9210/shipments"
    assert seen[0].headers["Idempotency-Key"] == "k1"


@pytest.mark.parametrize("status", [500, 502, 503, 429])
def test_5xx_and_429_are_retryable(status):
    with pytest.raises(StepError) as exc:
        client_returning(status).request("GET", "http://x/y")
    assert exc.value.retryable


@pytest.mark.parametrize("status", [400, 404, 409])
def test_4xx_is_permanent(status):
    with pytest.raises(StepError) as exc:
        client_returning(status, {"error": {"message": "nope"}}).request("GET", "http://x/y")
    assert not exc.value.retryable and exc.value.code == "http_client_error"
    assert "nope" in exc.value.message


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (httpx.ReadTimeout("t"), "http_timeout"),
        (httpx.ConnectError("c"), "http_connection_error"),
    ],
)
def test_transport_errors_are_retryable(error, code):
    with pytest.raises(StepError) as exc:
        client_returning(exc=error).request("GET", "http://x/y")
    assert exc.value.retryable and exc.value.code == code


def test_non_json_body_kept_as_text():
    def handler(request):
        return httpx.Response(200, text="plain")

    c = HttpClient(1, transport=httpx.MockTransport(handler))
    assert c.request("GET", "http://x/").body == "plain"

from relay.engine.errors import StepCall, StepError, Success


def handle(call: StepCall, deps) -> Success:
    p = call.params
    method = str(p.get("method", "GET")).upper()
    url = p.get("url")
    if not isinstance(url, str) or not url:
        raise StepError("invalid_param_value", "http_request 'url' must be a non-empty string")
    headers = p.get("headers") or {}
    if not isinstance(headers, dict):
        raise StepError("invalid_param_value", "http_request 'headers' must be an object")
    key = call.idempotency_key if method != "GET" else None
    result = deps.http.request(
        method,
        url,
        json=p.get("body") if method != "GET" else None,
        headers=headers,
        idempotency_key=key,
    )
    return Success({"status": result.status, "body": result.body})

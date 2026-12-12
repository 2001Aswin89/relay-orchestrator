"""Sensitive commerce action. The engine has already checked the approval gate
before this handler runs; amount_usd comes only from the definition (never templated)."""

from urllib.parse import quote

from relay.engine.errors import StepCall, StepError, Success


def handle(call: StepCall, deps) -> Success:
    p = call.params
    action, order_id = p.get("action"), p.get("order_id")
    if not isinstance(order_id, str) or not order_id:
        raise StepError("invalid_param_value", "order_action 'order_id' must be a non-empty string")
    base = f"{deps.mock_world_url.rstrip('/')}/orders/{quote(order_id, safe='')}"
    if action == "refund":
        payload = {}
        if p.get("amount_usd") is not None:
            payload["amount_usd"] = p["amount_usd"]
        url = f"{base}/refund"
    elif action == "replacement":
        payload, url = {}, f"{base}/replacement"
    else:
        raise StepError("invalid_param_value", f"unknown order action {action!r}")
    result = deps.http.request("POST", url, json=payload, idempotency_key=call.idempotency_key)
    body = result.body if isinstance(result.body, dict) else {}
    return Success({"status": body.get("status"), "reference_id": body.get("reference_id")})

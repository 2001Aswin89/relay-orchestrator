from relay.engine.errors import StepCall, StepError, Success


def handle(call: StepCall, deps) -> Success:
    p = call.params
    channel, to, message = p.get("channel"), p.get("to"), p.get("message")
    if not isinstance(to, str) or not to or not isinstance(message, str) or not message:
        raise StepError("invalid_param_value", "notify needs non-empty 'to' and 'message' strings")
    base = deps.mock_world_url.rstrip("/")
    if channel == "email":
        payload = {"to": to, "message": message}
        if p.get("subject") is not None:
            payload["subject"] = str(p["subject"])
        url = f"{base}/email/send"
    elif channel == "chat":
        payload = {"channel": to, "message": message}
        url = f"{base}/chat/message"
    else:
        raise StepError("invalid_param_value", f"unknown notify channel {channel!r}")
    result = deps.http.request("POST", url, json=payload, idempotency_key=call.idempotency_key)
    body = result.body if isinstance(result.body, dict) else {}
    return Success(
        {
            "delivered": bool(body.get("delivered", True)),
            "notification_id": body.get("notification_id"),
        }
    )

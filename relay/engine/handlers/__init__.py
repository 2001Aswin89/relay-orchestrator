"""Step handlers by node type. Each takes (StepCall, Deps) and returns an outcome
or raises StepError."""

from relay.engine.handlers import condition, delay, http_request, notify

HANDLERS = {
    "condition": condition.handle,
    "delay": delay.handle,
    "http_request": http_request.handle,
    "notify": notify.handle,
}

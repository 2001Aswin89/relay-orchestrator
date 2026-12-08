"""Step handlers by node type. Each takes (StepCall, Deps) and returns an outcome
or raises StepError."""

from relay.engine.handlers import ai, approval, condition, delay, http_request, notify, order_action

HANDLERS = {
    "ai": ai.handle,
    "approval": approval.handle,
    "condition": condition.handle,
    "delay": delay.handle,
    "http_request": http_request.handle,
    "notify": notify.handle,
    "order_action": order_action.handle,
}

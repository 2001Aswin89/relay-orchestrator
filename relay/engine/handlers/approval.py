from relay.engine.context import to_text
from relay.engine.errors import ApprovalSignal, StepCall


def handle(call: StepCall, deps) -> ApprovalSignal:
    return ApprovalSignal(to_text(call.params.get("message", "")))

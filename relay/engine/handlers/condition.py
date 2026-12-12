from relay.engine.errors import StepCall, StepError, Success
from relay.rules.conditions import ConditionError, evaluate


def handle(call: StepCall, deps) -> Success:
    p = call.params
    try:
        result = evaluate(p.get("left"), p.get("op"), p.get("right"))
    except ConditionError as exc:
        raise StepError(exc.code, exc.message) from None
    return Success({"result": result})

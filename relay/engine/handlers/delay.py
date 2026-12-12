from relay.engine.errors import DelaySignal, StepCall, StepError


def handle(call: StepCall, deps) -> DelaySignal:
    seconds = call.params.get("seconds")
    if isinstance(seconds, bool) or not isinstance(seconds, int | float) or seconds < 0:
        raise StepError("invalid_param_value", "delay 'seconds' must be a non-negative number")
    return DelaySignal(float(seconds))

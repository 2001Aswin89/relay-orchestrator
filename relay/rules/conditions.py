"""Condition operators for `condition` nodes."""

import json
import math
from typing import Any

OPERATORS = ("equals", "not_equals", "greater_than", "less_than", "contains")


class ConditionError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def as_text(value: Any) -> str:
    """String form used by equals/not_equals/contains. JSON-style for non-strings,
    so a typed template value (e.g. a number or boolean) compares naturally."""
    if isinstance(value, str):
        return value
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return json.dumps(value)


def as_number(value: Any, side: str) -> float:
    if isinstance(value, bool):
        raise ConditionError("non_numeric_comparison", f"{side} value {value!r} is not a number")
    if isinstance(value, int | float):
        number = float(value)
    else:
        try:
            number = float(str(value).strip())
        except ValueError:
            raise ConditionError(
                "non_numeric_comparison", f"{side} value {value!r} is not a number"
            ) from None
    if math.isnan(number):
        raise ConditionError("non_numeric_comparison", f"{side} value {value!r} is not a number")
    return number


def evaluate(left: Any, op: str, right: Any) -> bool:
    if op == "equals":
        return as_text(left) == as_text(right)
    if op == "not_equals":
        return as_text(left) != as_text(right)
    if op == "contains":
        return as_text(right) in as_text(left)
    if op == "greater_than":
        return as_number(left, "left") > as_number(right, "right")
    if op == "less_than":
        return as_number(left, "left") < as_number(right, "right")
    raise ConditionError("invalid_operator", f"unknown operator {op!r}")

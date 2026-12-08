import pytest

from relay.rules.conditions import ConditionError, evaluate


@pytest.mark.parametrize(
    ("left", "op", "right", "expected"),
    [
        ("refund_request", "equals", "refund_request", True),
        ("complaint", "equals", "refund_request", False),
        ("complaint", "not_equals", "refund_request", True),
        ("a", "not_equals", "a", False),
        ("processing", "equals", "shipped", False),
        ("hello world", "contains", "world", True),
        ("hello", "contains", "world", False),
        ("250", "greater_than", "100", True),
        (250, "greater_than", "100", True),
        (40, "greater_than", "100", False),
        ("99.5", "less_than", "100", True),
        (" 7 ", "less_than", "8", True),
        (100, "greater_than", 100, False),
        (250, "equals", "250", True),
        (250.0, "equals", "250", True),
        (True, "equals", "true", True),
    ],
)
def test_operators(left, op, right, expected):
    assert evaluate(left, op, right) is expected


@pytest.mark.parametrize(
    ("left", "right"),
    [("abc", "100"), ("100", "n/a"), (True, "1"), ("", "1"), ("nan", "1")],
)
@pytest.mark.parametrize("op", ["greater_than", "less_than"])
def test_non_numeric_comparison_errors(left, op, right):
    with pytest.raises(ConditionError) as exc:
        evaluate(left, op, right)
    assert exc.value.code == "non_numeric_comparison"


def test_unknown_operator():
    with pytest.raises(ConditionError) as exc:
        evaluate("a", "approx", "b")
    assert exc.value.code == "invalid_operator"

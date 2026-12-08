import pytest

from relay.engine.retry import backoff_seconds, should_retry


@pytest.mark.parametrize(
    ("attempt", "expected"), [(1, 2), (2, 4), (3, 8), (4, 16), (5, 30), (9, 30)]
)
def test_backoff_without_jitter(attempt, expected):
    assert backoff_seconds(attempt, 2, 30, rng=lambda: 0) == expected


@pytest.mark.parametrize("attempt", [1, 2, 3, 4, 5])
def test_backoff_jitter_at_most_20_percent(attempt):
    low = backoff_seconds(attempt, 2, 30, rng=lambda: 0)
    high = backoff_seconds(attempt, 2, 30, rng=lambda: 0.999999)
    assert low <= high <= low * 1.2


def test_should_retry():
    assert should_retry(True, 1, 5)
    assert should_retry(True, 4, 5)
    assert not should_retry(True, 5, 5)
    assert not should_retry(False, 1, 5)

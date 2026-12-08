"""Retry policy for transient step errors: exponential backoff with jitter,
scheduled through the queue (the worker is released between attempts)."""

import random


def backoff_seconds(
    attempt: int, base: float, maximum: float, jitter: float = 0.2, rng=random.random
) -> float:
    """Delay before the next attempt after `attempt` attempts have failed:
    min(maximum, base * 2^(attempt-1)) plus up to `jitter` (20%) extra."""
    delay = min(maximum, base * (2 ** max(attempt - 1, 0)))
    return delay + delay * jitter * rng()


def should_retry(retryable: bool, attempt: int, max_attempts: int) -> bool:
    return retryable and attempt < max_attempts

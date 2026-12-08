"""Secret masking for everything the API returns (P3)."""

import copy
from typing import Any

MASK = "***"


def mask_definition(definition: dict[str, Any] | None) -> dict[str, Any] | None:
    """Copy of a workflow definition with trigger.secret replaced by ***."""
    if not isinstance(definition, dict):
        return definition
    masked = copy.deepcopy(definition)
    trigger = masked.get("trigger")
    if isinstance(trigger, dict) and trigger.get("secret"):
        trigger["secret"] = MASK
    return masked


def mask_values(value: Any, secrets: list[str]) -> Any:
    """Recursively replaces any occurrence of the given secret strings with ***."""
    secrets = [s for s in secrets if s]
    if not secrets:
        return value
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, MASK)
        return value
    if isinstance(value, dict):
        return {k: mask_values(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_values(v, secrets) for v in value]
    return value

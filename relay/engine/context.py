"""RunContext and template resolution.

Templates look like {{ trigger.body.x }} or {{ nodes.<id>.output.y }}.
- A value that is exactly one template keeps the resolved value's native type.
- Templates inside longer text become strings (objects and lists as JSON).
- Nested dicts and lists are resolved recursively.
- A path that does not resolve raises TemplateError (code template_unresolved).
- Only params the catalog marks templatable are resolved.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any

from relay.rules.catalog import NodeSpec

TEMPLATE = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")
_MISSING = object()


class TemplateError(Exception):
    code = "template_unresolved"

    def __init__(self, expression: str, reason: str):
        super().__init__(f"cannot resolve {{{{{expression}}}}}: {reason}")
        self.expression = expression
        self.message = str(self)


@dataclass
class RunContext:
    """Data a step can read: the trigger body and the latest output of each node."""

    trigger_body: dict[str, Any] = field(default_factory=dict)
    node_outputs: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_steps(cls, run_input: dict[str, Any] | None, steps: list[Any]) -> "RunContext":
        """`steps` are Step rows (or objects with node_id/status/output/sequence).
        The latest succeeded output per node wins, which is correct in loops."""
        outputs: dict[str, Any] = {}
        for step in sorted(steps, key=lambda s: s.sequence):
            if step.status == "succeeded":
                outputs[step.node_id] = step.output
        return cls(trigger_body=dict(run_input or {}), node_outputs=outputs)

    def lookup(self, expression: str) -> Any:
        parts = [p for p in expression.split(".")]
        if any(p == "" for p in parts):
            raise TemplateError(expression, "malformed path")
        if parts[:2] == ["trigger", "body"]:
            value, rest = self.trigger_body, parts[2:]
        elif len(parts) >= 3 and parts[0] == "nodes" and parts[2] == "output":
            node_id = parts[1]
            if node_id not in self.node_outputs:
                raise TemplateError(expression, f"node '{node_id}' has no output yet")
            value, rest = self.node_outputs[node_id], parts[3:]
        else:
            raise TemplateError(
                expression, "path must start with trigger.body or nodes.<id>.output"
            )
        for i, key in enumerate(rest):
            value = _step_into(value, key)
            if value is _MISSING:
                walked = ".".join(parts[: len(parts) - len(rest) + i + 1])
                raise TemplateError(expression, f"'{walked}' does not exist")
        return value

    def render(self, value: Any) -> Any:
        if isinstance(value, str):
            return self._render_text(value)
        if isinstance(value, dict):
            return {k: self.render(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.render(v) for v in value]
        return value

    def _render_text(self, text: str) -> Any:
        whole = TEMPLATE.fullmatch(text)
        if whole:
            return self.lookup(whole.group(1))
        return TEMPLATE.sub(lambda m: to_text(self.lookup(m.group(1))), text)

    def resolve_params(self, params: dict[str, Any], spec: NodeSpec | None) -> dict[str, Any]:
        templatable = spec.templatable_params if spec else set()
        return {k: self.render(v) if k in templatable else v for k, v in params.items()}


def _step_into(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        return value.get(key, _MISSING)
    if isinstance(value, list):
        try:
            index = int(key)
        except ValueError:
            return _MISSING
        return value[index] if -len(value) <= index < len(value) else _MISSING
    return _MISSING


def to_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, bool) or value is None or isinstance(value, dict | list):
        return json.dumps(value)
    return str(value)

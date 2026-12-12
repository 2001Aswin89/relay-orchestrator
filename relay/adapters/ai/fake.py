"""Fake AI adapter for tests, CI and key-less demos.

- Scripted: give it a list of replies (strings or StepErrors); each call pops one.
- Default: builds a minimal object that satisfies the schema in the system
  message. For string enums it picks the first value mentioned in the user
  message, so a payload about a refund classifies as refund_request.
"""

import json
import re
from collections.abc import Callable
from typing import Any

from relay.adapters.ai.base import AIResponse
from relay.engine.errors import StepError

Reply = str | StepError | Callable[[list[dict[str, str]]], str]


class FakeAdapter:
    name = "fake"

    def __init__(self, replies: list[Reply] | None = None):
        self.replies = list(replies) if replies is not None else None
        self.calls: list[list[dict[str, str]]] = []

    def complete(self, messages: list[dict[str, str]]) -> AIResponse:
        self.calls.append([dict(m) for m in messages])
        if self.replies is None:
            text = json.dumps(generate(schema_from(messages), user_text(messages)))
        else:
            if not self.replies:
                raise AssertionError("FakeAdapter ran out of scripted replies")
            reply = self.replies.pop(0)
            if isinstance(reply, StepError):
                raise reply
            text = reply(messages) if callable(reply) else reply
        prompt = sum(len(m["content"].split()) for m in messages)
        return AIResponse(text=text, prompt_tokens=prompt, completion_tokens=len(text.split()))


def schema_from(messages: list[dict[str, str]]) -> dict[str, Any]:
    system = next((m["content"] for m in messages if m["role"] == "system"), "")
    match = re.search(r"<schema>(.*?)</schema>", system, re.S)
    return json.loads(match.group(1)) if match else {"type": "object"}


def user_text(messages: list[dict[str, str]]) -> str:
    return " ".join(m["content"] for m in messages if m["role"] == "user").lower()


def generate(schema: dict[str, Any], text: str) -> Any:
    if "enum" in schema:
        values = schema["enum"]
        for v in values:
            if isinstance(v, str) and (v.lower() in text or v.split("_")[0].lower() in text):
                return v
        return values[0]
    if "const" in schema:
        return schema["const"]
    kind = schema.get("type", "object")
    if isinstance(kind, list):
        kind = kind[0]
    if kind == "object":
        props = schema.get("properties", {})
        return {
            k: generate(v, text) for k, v in props.items() if k in schema.get("required", props)
        }
    if kind == "array":
        return [generate(schema.get("items", {}), text)] * int(schema.get("minItems", 0))
    if kind in ("number", "integer"):
        return schema.get("minimum", 0)
    if kind == "boolean":
        return False
    if kind == "null":
        return None
    out = "fake summary"
    return out[: schema.get("maxLength", len(out))]

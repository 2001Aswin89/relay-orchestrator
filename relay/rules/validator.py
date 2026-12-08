"""Publish validation (the rule engine). Returns every problem, each with a code.

Errors block publish; warnings do not. Cycles are allowed.
"""

from dataclasses import asdict, dataclass, field
from typing import Any

from relay.rules import graph
from relay.rules.catalog import Catalog, ParamSpec, get_catalog

REQUIRED_KEYS = ("id", "name", "trigger", "entry", "limits", "nodes")


@dataclass(frozen=True)
class Problem:
    code: str
    message: str
    node_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class ValidationResult:
    errors: list[Problem] = field(default_factory=list)
    warnings: list[Problem] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _is_template(value: Any) -> bool:
    return isinstance(value, str) and "{{" in value and "}}" in value


def _type_ok(spec: ParamSpec, value: Any) -> bool:
    if spec.templatable and _is_template(value):
        return True
    match spec.type:
        case "string":
            return isinstance(value, str)
        case "number":
            return isinstance(value, int | float) and not isinstance(value, bool)
        case "object":
            return isinstance(value, dict)
        case "boolean":
            return isinstance(value, bool)
    return True


def structural_problems(definition: Any) -> list[Problem]:
    """Shape check used when a draft is created or updated."""
    if not isinstance(definition, dict):
        return [Problem("invalid_shape", "definition must be a JSON object")]
    problems = [
        Problem("invalid_shape", f"missing required key '{key}'")
        for key in REQUIRED_KEYS
        if key not in definition
    ]
    if "id" in definition and (not isinstance(definition["id"], str) or not definition["id"]):
        problems.append(Problem("invalid_shape", "'id' must be a non-empty string"))
    if "name" in definition and not isinstance(definition["name"], str):
        problems.append(Problem("invalid_shape", "'name' must be a string"))
    if "trigger" in definition and not isinstance(definition["trigger"], dict):
        problems.append(Problem("invalid_shape", "'trigger' must be an object"))
    if "limits" in definition and not isinstance(definition["limits"], dict):
        problems.append(Problem("invalid_shape", "'limits' must be an object"))
    nodes = definition.get("nodes")
    if "nodes" in definition:
        if not isinstance(nodes, list) or not nodes:
            problems.append(Problem("invalid_shape", "'nodes' must be a non-empty list"))
        else:
            for i, node in enumerate(nodes):
                if not isinstance(node, dict):
                    problems.append(Problem("invalid_shape", f"nodes[{i}] must be an object"))
                elif not isinstance(node.get("id"), str) or not node.get("id"):
                    problems.append(Problem("invalid_shape", f"nodes[{i}] needs a string 'id'"))
                elif not isinstance(node.get("type"), str):
                    problems.append(
                        Problem("invalid_shape", "node needs a string 'type'", node["id"])
                    )
                elif "params" in node and not isinstance(node["params"], dict):
                    problems.append(
                        Problem("invalid_shape", "'params' must be an object", node["id"])
                    )
    return problems


def _trigger_problems(trigger: dict[str, Any], catalog: Catalog) -> list[Problem]:
    ttype = trigger.get("type")
    spec = catalog.triggers.get(ttype) if isinstance(ttype, str) else None
    if spec is None:
        return [Problem("invalid_trigger", f"unknown trigger type {ttype!r}")]
    problems = []
    for name, p in spec.config.items():
        value = trigger.get(name)
        if p.required and (value is None or value == ""):
            problems.append(Problem("invalid_trigger", f"{ttype} trigger requires '{name}'"))
        elif value is not None and not _type_ok(p, value):
            problems.append(Problem("invalid_trigger", f"trigger '{name}' must be a {p.type}"))
    return problems


def _node_problems(node: dict[str, Any], ids: set[str], catalog: Catalog) -> list[Problem]:
    nid, ntype = node["id"], node["type"]
    spec = catalog.node(ntype)
    if spec is None:
        return [Problem("invalid_node_type", f"unknown node type '{ntype}'", nid)]
    problems: list[Problem] = []
    params = node.get("params") or {}
    for name, p in spec.params.items():
        if name not in params or params[name] is None:
            if p.required:
                problems.append(
                    Problem("missing_required_param", f"{ntype} requires param '{name}'", nid)
                )
            continue
        value = params[name]
        if not _type_ok(p, value):
            problems.append(
                Problem("invalid_param_value", f"param '{name}' must be a {p.type}", nid)
            )
        elif p.enum and not _is_template(value) and value not in p.enum:
            allowed = ", ".join(p.enum)
            problems.append(
                Problem("invalid_param_value", f"param '{name}' must be one of: {allowed}", nid)
            )
    if ntype == "delay" and isinstance(params.get("seconds"), int | float):
        if params["seconds"] < 0:
            problems.append(Problem("invalid_param_value", "'seconds' must be >= 0", nid))

    edge_keys = spec.branches if spec.branches else ("next",)
    for key in edge_keys:
        target = node.get(key)
        if target is None:
            if spec.branches:
                problems.append(
                    Problem("dangling_reference", f"{ntype} node needs '{key}'", nid)
                )
            continue
        if not isinstance(target, str) or target not in ids:
            problems.append(
                Problem("dangling_reference", f"'{key}' points to unknown node {target!r}", nid)
            )
    return problems


def validate_definition(definition: Any, catalog: Catalog | None = None) -> ValidationResult:
    catalog = catalog or get_catalog()
    result = ValidationResult(errors=structural_problems(definition))
    if not isinstance(definition, dict):
        return result
    nodes = definition.get("nodes") if isinstance(definition.get("nodes"), list) else []
    nodes = [n for n in nodes if isinstance(n, dict) and isinstance(n.get("id"), str)]

    if isinstance(definition.get("trigger"), dict):
        result.errors += _trigger_problems(definition["trigger"], catalog)

    ids: set[str] = set()
    for node in nodes:
        if node["id"] in ids:
            result.errors.append(
                Problem("duplicate_node_id", f"node id '{node['id']}' is used twice", node["id"])
            )
        ids.add(node["id"])

    for node in nodes:
        if isinstance(node.get("type"), str):
            result.errors += _node_problems(node, ids, catalog)

    if "entry" in definition and definition["entry"] not in ids:
        result.errors.append(
            Problem("invalid_entry", f"entry {definition['entry']!r} is not a node id")
        )

    limits = definition.get("limits")
    if isinstance(limits, dict):
        max_steps = limits.get("max_steps")
        if isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps <= 0:
            result.errors.append(
                Problem("invalid_limits", "limits.max_steps must be a positive integer")
            )
        for key in ("timeout_seconds", "max_ai_tokens"):
            value = limits.get(key)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int | float) or value < 0
            ):
                result.errors.append(
                    Problem("invalid_limits", f"limits.{key} must be a non-negative number")
                )

    if result.errors:
        return result

    for nid in graph.unreachable(definition):
        result.warnings.append(
            Problem("unreachable_node", f"node '{nid}' cannot be reached from entry", nid)
        )
    for nid in graph.unguarded_sensitive_nodes(definition, catalog):
        result.warnings.append(
            Problem(
                "approval_not_guaranteed",
                f"node '{nid}' requires approval but is reachable without an approval node;"
                " the engine will refuse it at run time",
                nid,
            )
        )
    return result

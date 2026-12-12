"""Workflow graph helpers. A workflow is a directed graph; cycles are allowed
(bounded at run time by limits.max_steps)."""

from collections import deque
from typing import Any

from relay.rules.catalog import Catalog

EDGE_KEYS = ("next", "on_true", "on_false")


def successors(node: dict[str, Any]) -> list[str]:
    return [node[k] for k in EDGE_KEYS if isinstance(node.get(k), str) and node.get(k)]


def node_map(definition: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        n["id"]: n
        for n in definition.get("nodes", [])
        if isinstance(n, dict) and isinstance(n.get("id"), str)
    }


def reachable(definition: dict[str, Any]) -> set[str]:
    nodes = node_map(definition)
    entry = definition.get("entry")
    if entry not in nodes:
        return set()
    seen = {entry}
    queue = deque([entry])
    while queue:
        for nxt in successors(nodes[queue.popleft()]):
            if nxt in nodes and nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def unreachable(definition: dict[str, Any]) -> list[str]:
    seen = reachable(definition)
    return [nid for nid in node_map(definition) if nid not in seen]


def unguarded_sensitive_nodes(definition: dict[str, Any], catalog: Catalog) -> list[str]:
    """Nodes whose type requires approval and that can be reached from `entry` along
    some path without passing an `approval` node first."""
    nodes = node_map(definition)
    entry = definition.get("entry")
    if entry not in nodes:
        return []
    # State = (node id, whether an approval node has been passed on this path).
    start = (entry, False)
    seen = {start}
    queue = deque([start])
    flagged: list[str] = []
    while queue:
        nid, approved = queue.popleft()
        node = nodes[nid]
        spec = catalog.node(node.get("type", ""))
        if spec and spec.requires_approval and not approved and nid not in flagged:
            flagged.append(nid)
        passed = approved or node.get("type") == "approval"
        for nxt in successors(node):
            state = (nxt, passed)
            if nxt in nodes and state not in seen:
                seen.add(state)
                queue.append(state)
    return flagged

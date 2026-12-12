"""Node and trigger catalog, loaded from the provided data/node_catalog.json."""

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_DIR = Path(os.environ.get("RELAY_DATA_DIR", Path(__file__).resolve().parents[2] / "data"))


@dataclass(frozen=True)
class ParamSpec:
    name: str
    type: str
    required: bool = False
    templatable: bool = False
    enum: tuple[str, ...] | None = None


@dataclass(frozen=True)
class NodeSpec:
    type: str
    side_effect: bool
    requires_approval: bool
    params: dict[str, ParamSpec] = field(default_factory=dict)
    branches: tuple[str, ...] = ()

    @property
    def templatable_params(self) -> set[str]:
        return {name for name, p in self.params.items() if p.templatable}


@dataclass(frozen=True)
class TriggerSpec:
    type: str
    config: dict[str, ParamSpec] = field(default_factory=dict)


def _param(name: str, raw: dict[str, Any]) -> ParamSpec:
    enum = raw.get("enum")
    return ParamSpec(
        name=name,
        type=raw.get("type", "string"),
        required=bool(raw.get("required", False)),
        templatable=bool(raw.get("templatable", False)),
        enum=tuple(enum) if enum else None,
    )


@dataclass(frozen=True)
class Catalog:
    nodes: dict[str, NodeSpec]
    triggers: dict[str, TriggerSpec]

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Catalog":
        nodes = {
            n["type"]: NodeSpec(
                type=n["type"],
                side_effect=bool(n.get("side_effect", False)),
                requires_approval=bool(n.get("requires_approval", False)),
                params={k: _param(k, v) for k, v in n.get("params", {}).items()},
                branches=tuple(n.get("branches", ())),
            )
            for n in raw["nodes"]
        }
        triggers = {
            t["type"]: TriggerSpec(
                type=t["type"],
                config={k: _param(k, v) for k, v in t.get("config", {}).items()},
            )
            for t in raw["triggers"]
        }
        return cls(nodes=nodes, triggers=triggers)

    def node(self, node_type: str) -> NodeSpec | None:
        return self.nodes.get(node_type)


@lru_cache
def get_catalog() -> Catalog:
    with open(DATA_DIR / "node_catalog.json", encoding="utf-8") as f:
        return Catalog.from_dict(json.load(f))

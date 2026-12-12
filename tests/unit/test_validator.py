import copy
import json
from pathlib import Path

import pytest

from relay.rules.catalog import get_catalog
from relay.rules.validator import structural_problems, validate_definition

ROOT = Path(__file__).resolve().parents[2]
SEEDS = json.loads((ROOT / "data" / "seed_workflows.json").read_text(encoding="utf-8"))["workflows"]
LIMITS = {"max_steps": 5, "timeout_seconds": 60, "max_ai_tokens": 0}


def wf(*nodes, entry="n1", trigger=None, limits=None):
    return {
        "id": "wf_x",
        "name": "x",
        "trigger": trigger or {"type": "manual"},
        "entry": entry,
        "limits": limits or dict(LIMITS),
        "nodes": list(nodes),
    }


def codes(result):
    return [p.code for p in result.errors]


@pytest.mark.parametrize("seed", SEEDS, ids=[s["id"] for s in SEEDS])
def test_seed_workflows_validate_cleanly(seed):
    result = validate_definition(seed)
    assert result.errors == []
    assert result.warnings == []


# The three broken definitions from scripts/smoke_test.py section 3.
@pytest.mark.parametrize(
    ("node", "code"),
    [
        ({"id": "n1", "type": "teleport", "params": {}, "next": None}, "invalid_node_type"),
        (
            {"id": "n1", "type": "notify", "params": {"channel": "chat"}, "next": None},
            "missing_required_param",
        ),
        (
            {"id": "n1", "type": "delay", "params": {"seconds": 1}, "next": "ghost"},
            "dangling_reference",
        ),
    ],
)
def test_smoke_bad_cases_rejected_with_own_code(node, code):
    result = validate_definition(wf(node))
    assert set(codes(result)) == {code}
    assert all(p.message for p in result.errors)


def test_missing_required_param_names_each_missing_param():
    result = validate_definition(wf({"id": "n1", "type": "notify", "params": {"channel": "chat"}}))
    messages = " ".join(p.message for p in result.errors)
    assert set(codes(result)) == {"missing_required_param"}
    assert "'to'" in messages and "'message'" in messages


def test_loop_is_accepted():
    definition = copy.deepcopy(next(s for s in SEEDS if s["id"] == "wf_runaway"))
    assert validate_definition(definition).ok


def test_self_loop_is_accepted():
    node = {"id": "n1", "type": "delay", "params": {"seconds": 1}, "next": "n1"}
    assert validate_definition(wf(node)).ok


def test_duplicate_node_ids_rejected():
    node = {"id": "n1", "type": "delay", "params": {"seconds": 1}, "next": None}
    assert "duplicate_node_id" in codes(validate_definition(wf(node, dict(node))))


def test_bad_entry_rejected():
    node = {"id": "n1", "type": "delay", "params": {"seconds": 1}}
    assert codes(validate_definition(wf(node, entry="nope"))) == ["invalid_entry"]


def test_bad_enum_rejected():
    node = {"id": "n1", "type": "notify", "params": {"channel": "sms", "to": "x", "message": "m"}}
    assert codes(validate_definition(wf(node))) == ["invalid_param_value"]


def test_bad_operator_rejected():
    node = {
        "id": "n1",
        "type": "condition",
        "params": {"left": "a", "op": "approx", "right": "b"},
        "on_true": "n1",
        "on_false": "n1",
    }
    assert codes(validate_definition(wf(node))) == ["invalid_param_value"]


def test_condition_missing_branch_rejected():
    cond = {
        "id": "n1",
        "type": "condition",
        "params": {"left": "a", "op": "equals", "right": "b"},
        "on_true": "n2",
    }
    end = {"id": "n2", "type": "delay", "params": {"seconds": 0}}
    result = validate_definition(wf(cond, end))
    assert codes(result) == ["dangling_reference"]
    assert result.errors[0].node_id == "n1"


def test_condition_dangling_branch_rejected():
    cond = {
        "id": "n1",
        "type": "condition",
        "params": {"left": "a", "op": "equals", "right": "b"},
        "on_true": "n1",
        "on_false": "ghost",
    }
    assert codes(validate_definition(wf(cond))) == ["dangling_reference"]


def test_number_param_must_be_number_and_not_template_when_not_templatable():
    node = {"id": "n1", "type": "delay", "params": {"seconds": "{{trigger.body.wait}}"}}
    assert codes(validate_definition(wf(node))) == ["invalid_param_value"]
    node["params"]["seconds"] = "5"
    assert codes(validate_definition(wf(node))) == ["invalid_param_value"]


def test_template_allowed_on_templatable_param():
    node = {
        "id": "n1",
        "type": "notify",
        "params": {"channel": "chat", "to": "{{trigger.body.c}}", "message": "hi"},
    }
    assert validate_definition(wf(node)).ok


@pytest.mark.parametrize(
    ("trigger", "ok"),
    [
        ({"type": "webhook", "secret": "s3cret"}, True),
        ({"type": "webhook"}, False),
        ({"type": "webhook", "secret": ""}, False),
        ({"type": "carrier_pigeon"}, False),
        ({"type": "manual"}, True),
    ],
)
def test_trigger_checks(trigger, ok):
    node = {"id": "n1", "type": "delay", "params": {"seconds": 1}}
    result = validate_definition(wf(node, trigger=trigger))
    assert result.ok is ok
    if not ok:
        assert codes(result) == ["invalid_trigger"]


@pytest.mark.parametrize("max_steps", [0, -1, "10", 2.5, None, True])
def test_invalid_limits(max_steps):
    node = {"id": "n1", "type": "delay", "params": {"seconds": 1}}
    result = validate_definition(wf(node, limits={"max_steps": max_steps}))
    assert codes(result) == ["invalid_limits"]


def test_missing_top_level_keys_reported_all_at_once():
    problems = structural_problems({"id": "wf_x"})
    assert {p.code for p in problems} == {"invalid_shape"}
    assert len(problems) == 5


@pytest.mark.parametrize(
    "bad",
    [[], "x", {"id": "a", "name": "a", "trigger": {}, "entry": "n", "limits": {}, "nodes": []}],
)
def test_invalid_shape(bad):
    assert "invalid_shape" in codes(validate_definition(bad))


def test_all_problems_returned_not_just_first():
    nodes = [
        {"id": "n1", "type": "teleport", "next": "n2"},
        {"id": "n2", "type": "notify", "params": {"channel": "chat"}, "next": "ghost"},
    ]
    result = validate_definition(wf(*nodes, entry="zzz"))
    assert {
        "invalid_node_type",
        "missing_required_param",
        "dangling_reference",
        "invalid_entry",
    } <= set(codes(result))


def test_ai_to_order_action_without_approval_warns_but_publishes():
    nodes = [
        {
            "id": "classify",
            "type": "ai",
            "params": {"prompt": "p", "output_schema": {"type": "object"}},
            "next": "refund",
        },
        {
            "id": "refund",
            "type": "order_action",
            "params": {"action": "refund", "order_id": "ord_1"},
        },
    ]
    result = validate_definition(wf(*nodes, entry="classify"))
    assert result.ok
    assert [w.code for w in result.warnings] == ["approval_not_guaranteed"]
    assert result.warnings[0].node_id == "refund"


def test_order_action_reachable_by_one_unguarded_path_warns():
    nodes = [
        {
            "id": "c",
            "type": "condition",
            "params": {"left": "a", "op": "equals", "right": "a"},
            "on_true": "gate",
            "on_false": "refund",
        },
        {"id": "gate", "type": "approval", "params": {"message": "ok?"}, "next": "refund"},
        {"id": "refund", "type": "order_action", "params": {"action": "refund", "order_id": "o"}},
    ]
    result = validate_definition(wf(*nodes, entry="c"))
    assert [w.code for w in result.warnings] == ["approval_not_guaranteed"]


def test_unreachable_node_warns():
    nodes = [
        {"id": "n1", "type": "delay", "params": {"seconds": 1}},
        {"id": "orphan", "type": "delay", "params": {"seconds": 1}},
    ]
    result = validate_definition(wf(*nodes))
    assert result.ok
    assert [(w.code, w.node_id) for w in result.warnings] == [("unreachable_node", "orphan")]


def test_catalog_flags():
    catalog = get_catalog()
    assert catalog.node("order_action").requires_approval
    assert catalog.node("notify").side_effect
    assert not catalog.node("condition").side_effect
    assert catalog.node("condition").branches == ("on_true", "on_false")
    assert "to" in catalog.node("notify").templatable_params
    assert "seconds" not in catalog.node("delay").templatable_params

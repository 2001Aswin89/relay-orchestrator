from types import SimpleNamespace

import pytest

from relay.engine.context import RunContext, TemplateError
from relay.rules.catalog import get_catalog


def ctx(body=None, outputs=None):
    return RunContext(trigger_body=body or {}, node_outputs=outputs or {})


def test_whole_template_keeps_native_type():
    c = ctx({"amount_usd": 250, "flag": True, "items": [1, 2], "meta": {"a": 1}})
    assert c.render("{{trigger.body.amount_usd}}") == 250
    assert c.render("{{ trigger.body.flag }}") is True
    assert c.render("{{trigger.body.items}}") == [1, 2]
    assert c.render("{{trigger.body.meta}}") == {"a": 1}


def test_dollar_prefix_and_embedded_text_become_strings():
    c = ctx({"amount_usd": 250, "description": "Team lunch"})
    assert c.render("${{trigger.body.amount_usd}}") == "$250"
    assert (
        c.render("Expense of ${{trigger.body.amount_usd}} ({{trigger.body.description}})")
        == "Expense of $250 (Team lunch)"
    )


def test_embedded_values_formatting():
    c = ctx({"f": 12.0, "g": 12.5, "b": False, "n": None, "o": {"k": "v"}, "l": [1]})
    assert c.render("{{trigger.body.f}}|{{trigger.body.g}}|{{trigger.body.b}}") == "12|12.5|false"
    assert c.render("x{{trigger.body.n}}") == "xnull"
    assert c.render("o={{trigger.body.o}} l={{trigger.body.l}}") == 'o={"k": "v"} l=[1]'


def test_nested_body_resolved_recursively():
    c = ctx({"order_id": "ord_2002", "qty": 2})
    body = {"order": {"id": "{{trigger.body.order_id}}", "lines": ["{{trigger.body.qty}}", "x"]}}
    assert c.render(body) == {"order": {"id": "ord_2002", "lines": [2, "x"]}}


def test_node_output_paths_and_list_index():
    c = ctx(
        outputs={
            "check_order": {"status": 200, "body": {"status": "processing", "tags": ["a", "b"]}}
        }
    )
    assert c.render("{{nodes.check_order.output.body.status}}") == "processing"
    assert c.render("{{nodes.check_order.output.body.tags.1}}") == "b"
    assert c.render("{{nodes.check_order.output.status}}") == 200


@pytest.mark.parametrize(
    "template",
    [
        "{{trigger.body.missing}}",
        "{{trigger.body.a.b}}",
        "hello {{trigger.body.missing}}",
        "{{nodes.ghost.output.x}}",
        "{{nodes.n1.output.nope}}",
        "{{nodes.n1.output.list.5}}",
        "{{env.SECRET}}",
        "{{trigger.headers.x}}",
        "{{trigger..body}}",
    ],
)
def test_missing_path_raises_template_unresolved(template):
    c = ctx({"a": 1}, {"n1": {"list": [1]}})
    with pytest.raises(TemplateError) as exc:
        c.render(template)
    assert exc.value.code == "template_unresolved"
    assert "cannot resolve" in exc.value.message


def test_null_value_is_not_missing():
    assert ctx({"x": None}).render("{{trigger.body.x}}") is None


def test_text_without_templates_untouched():
    assert ctx().render("plain {text} and }} {{") == "plain {text} and }} {{"


def test_latest_output_wins_in_loops():
    steps = [
        SimpleNamespace(sequence=1, node_id="check", status="succeeded", output={"n": 1}),
        SimpleNamespace(sequence=2, node_id="hold", status="succeeded", output={}),
        SimpleNamespace(sequence=3, node_id="check", status="succeeded", output={"n": 2}),
        SimpleNamespace(sequence=4, node_id="check", status="running", output=None),
    ]
    c = RunContext.from_steps({"k": "v"}, steps)
    assert c.render("{{nodes.check.output.n}}") == 2
    assert c.render("{{trigger.body.k}}") == "v"


def test_only_templatable_params_resolved():
    catalog = get_catalog()
    c = ctx({"to": "a@example.com"})
    notify = {"channel": "{{trigger.body.to}}", "to": "{{trigger.body.to}}", "message": "hi"}
    assert c.resolve_params(notify, catalog.node("notify")) == {
        "channel": "{{trigger.body.to}}",
        "to": "a@example.com",
        "message": "hi",
    }
    ai = {"prompt": "{{trigger.body.to}}", "output_schema": {"const": "{{trigger.body.to}}"}}
    assert c.resolve_params(ai, catalog.node("ai"))["output_schema"] == {
        "const": "{{trigger.body.to}}"
    }

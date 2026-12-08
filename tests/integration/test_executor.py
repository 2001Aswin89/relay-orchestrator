import json
import urllib.request
from pathlib import Path

import pytest
from sqlalchemy import select

from relay.adapters.http_client import HttpClient
from relay.config import Settings
from relay.engine import claim
from relay.engine.executor import Executor
from relay.models import Run, Step, Workflow
from relay.runs import enqueue
from relay.seed import seed

ROOT = Path(__file__).resolve().parents[2]
WORKER = "test-worker"


@pytest.fixture
def executor(db, mock_world):
    settings = Settings(
        mock_world_url=mock_world, url_rewrites=f"http://localhost:9210=>{mock_world}"
    )
    http = HttpClient(5, settings.url_rewrite_pairs)
    return Executor(db, WORKER, settings=settings, http=http)


@pytest.fixture(autouse=True)
def seeded(db):
    with db() as s:
        seed(s)
        s.commit()


def ledger(mock_world):
    return json.load(urllib.request.urlopen(f"{mock_world}/admin/ledger", timeout=5))["entries"]


def add_workflow(db, definition):
    with db() as s:
        s.add(
            Workflow(
                id=definition["id"],
                name=definition["name"],
                status="published",
                version=1,
                draft_definition=definition,
                published_definition=definition,
            )
        )
        s.commit()


def run_workflow(db, executor, workflow_id, body=None, trigger="manual"):
    with db() as s:
        run = enqueue(s, s.get(Workflow, workflow_id), trigger, body or {})
        s.commit()
        run_id = run.id
    with db() as s:
        assert claim.claim(s, WORKER, 120) == run_id
    executor.process(run_id)
    with db() as s:
        run = s.get(Run, run_id)
        steps = s.scalars(select(Step).where(Step.run_id == run_id).order_by(Step.sequence)).all()
    return run, steps


def wf(wid, entry, *nodes, max_steps=10):
    return {
        "id": wid,
        "name": wid,
        "trigger": {"type": "manual"},
        "entry": entry,
        "limits": {"max_steps": max_steps},
        "nodes": list(nodes),
    }


def test_small_expense_succeeds_with_one_keyed_email(db, executor, mock_world):
    body = {"employee_email": "dev@example.com", "amount_usd": 40, "description": "Team lunch"}
    run, steps = run_workflow(db, executor, "wf_expense_approval", body, "webhook")
    assert run.status == "succeeded" and run.error is None and run.finished_at
    assert run.lease_owner is None
    assert [(s.node_id, s.status) for s in steps] == [
        ("is_large", "succeeded"),
        ("auto_ok", "succeeded"),
    ]
    assert steps[0].output == {"result": False}
    assert steps[0].idempotency_key is None
    assert steps[1].idempotency_key == f"{run.id}:auto_ok:2"
    assert steps[1].resolved_input["message"].startswith("Your expense of $40 (Team lunch)")
    assert steps[1].output["delivered"] is True
    entries = ledger(mock_world)
    assert len(entries) == 1
    assert entries[0]["action"] == "email.send"
    assert entries[0]["idempotency_key"] == steps[1].idempotency_key
    assert entries[0]["payload"]["to"] == "dev@example.com"
    assert run.steps_executed == 2 and run.current_node_id == "auto_ok"


@pytest.mark.parametrize(("amount", "channel"), [(500, "#big"), (5, "#small")])
def test_both_condition_branches(db, executor, mock_world, amount, channel):
    add_workflow(
        db,
        wf(
            "wf_branch",
            "check",
            {
                "id": "check",
                "type": "condition",
                "on_true": "big",
                "on_false": "small",
                "params": {"left": "{{trigger.body.amount}}", "op": "greater_than", "right": "100"},
            },
            {
                "id": "big",
                "type": "notify",
                "params": {"channel": "chat", "to": "#big", "message": "big"},
            },
            {
                "id": "small",
                "type": "notify",
                "params": {"channel": "chat", "to": "#small", "message": "small"},
            },
        ),
    )
    run, steps = run_workflow(db, executor, "wf_branch", {"amount": amount})
    assert run.status == "succeeded"
    assert [e["payload"]["channel"] for e in ledger(mock_world)] == [channel]


def test_template_unresolved_fails_run(db, executor, mock_world):
    add_workflow(
        db,
        wf(
            "wf_tpl",
            "n1",
            {
                "id": "n1",
                "type": "notify",
                "params": {"channel": "chat", "to": "#x", "message": "hi {{trigger.body.nope}}"},
            },
        ),
    )
    run, steps = run_workflow(db, executor, "wf_tpl")
    assert run.status == "failed"
    assert run.error["code"] == "template_unresolved" and run.error["node_id"] == "n1"
    assert steps[0].status == "failed" and steps[0].error["retryable"] is False
    assert ledger(mock_world) == []


def test_non_numeric_condition_fails(db, executor):
    add_workflow(
        db,
        wf(
            "wf_nn",
            "c",
            {
                "id": "c",
                "type": "condition",
                "on_true": "c",
                "on_false": "c",
                "params": {"left": "abc", "op": "greater_than", "right": "1"},
            },
        ),
    )
    run, _ = run_workflow(db, executor, "wf_nn")
    assert run.status == "failed" and run.error["code"] == "non_numeric_comparison"


def test_mock_world_404_fails_permanently(db, executor, mock_world):
    add_workflow(
        db,
        wf(
            "wf_404",
            "ship",
            {
                "id": "ship",
                "type": "http_request",
                "params": {
                    "method": "POST",
                    "url": "http://localhost:9210/shipments",
                    "body": {"order_id": "ord_nope"},
                },
            },
        ),
    )
    run, steps = run_workflow(db, executor, "wf_404")
    assert run.status == "failed" and run.error["code"] == "http_client_error"
    assert "404" in run.error["message"]
    assert steps[0].attempt == 1


def test_url_rewrite_reaches_mock_world(db, executor, mock_world):
    add_workflow(
        db,
        wf(
            "wf_rw",
            "get",
            {
                "id": "get",
                "type": "http_request",
                "next": "ship",
                "params": {"method": "GET", "url": "http://localhost:9210/orders/ord_2002"},
            },
            {
                "id": "ship",
                "type": "http_request",
                "params": {
                    "method": "POST",
                    "url": "http://localhost:9210/shipments",
                    "body": {"order_id": "{{nodes.get.output.body.order_id}}"},
                },
            },
        ),
    )
    run, steps = run_workflow(db, executor, "wf_rw")
    assert run.status == "succeeded"
    assert steps[0].output["status"] == 200
    assert steps[0].output["body"]["status"] == "delivered"
    assert steps[1].output["status"] == 201
    [entry] = ledger(mock_world)
    assert entry["action"] == "shipment.create"
    assert entry["payload"] == {"order_id": "ord_2002"}
    assert entry["idempotency_key"] == f"{run.id}:ship:2"


def test_step_cap_stops_loop(db, executor):
    add_workflow(
        db,
        wf(
            "wf_loop",
            "n1",
            {"id": "n1", "type": "delay", "params": {"seconds": 0}, "next": "n1"},
            max_steps=3,
        ),
    )
    run, steps = run_workflow(db, executor, "wf_loop")
    assert run.status == "failed"
    assert run.error["code"] == "max_steps_exceeded"
    assert run.error["message"] == "max_steps cap (3) exceeded before node n1"
    assert len(steps) == 3 and run.steps_executed == 3


def test_order_action_without_approval_never_executes(db, executor, mock_world):
    add_workflow(
        db,
        wf(
            "wf_bypass",
            "refund",
            {
                "id": "refund",
                "type": "order_action",
                "params": {"action": "refund", "order_id": "ord_2002"},
            },
        ),
    )
    run, steps = run_workflow(db, executor, "wf_bypass")
    assert run.status == "failed" and run.error["code"] == "approval_required"
    assert ledger(mock_world) == []


def test_delay_releases_run_until_due(db, executor):
    add_workflow(db, wf("wf_wait", "d", {"id": "d", "type": "delay", "params": {"seconds": 30}}))
    run, steps = run_workflow(db, executor, "wf_wait")
    assert run.status == "running" and run.lease_owner is None
    assert steps[0].status == "waiting" and steps[0].resume_at == run.available_at


def test_cancel_requested_stops_before_next_step(db, executor, mock_world):
    with db() as s:
        run = enqueue(s, s.get(Workflow, "wf_runaway"), "manual", {})
        run.cancel_requested = True
        s.commit()
        run_id = run.id
    with db() as s:
        claim.claim(s, WORKER, 120)
    executor.process(run_id)
    with db() as s:
        run = s.get(Run, run_id)
        assert run.status == "cancelled" and run.steps_executed == 0


def test_executor_without_lease_does_nothing(db, executor):
    with db() as s:
        run = enqueue(s, s.get(Workflow, "wf_runaway"), "manual", {})
        s.commit()
        run_id = run.id
    executor.process(run_id)
    with db() as s:
        assert s.get(Run, run_id).status == "queued"


def test_trace_masks_webhook_secret(db, executor):
    secret = "whsec_mask_me_123"
    d = wf(
        "wf_sec",
        "n1",
        {
            "id": "n1",
            "type": "notify",
            "params": {"channel": "chat", "to": "#x", "message": "{{trigger.body.text}}"},
        },
    )
    d["trigger"] = {"type": "webhook", "secret": secret}
    add_workflow(db, d)
    run, steps = run_workflow(db, executor, "wf_sec", {"text": f"leak {secret}"}, "webhook")
    assert run.status == "succeeded"
    assert steps[0].resolved_input["message"] == "leak ***"

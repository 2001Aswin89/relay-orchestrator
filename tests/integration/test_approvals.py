import json
import threading
import urllib.request
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from relay.adapters.http_client import HttpClient
from relay.config import Settings
from relay.engine import claim
from relay.engine.executor import Executor
from relay.models import Approval, Run, Step, Workflow
from relay.runs import enqueue
from relay.seed import seed

WORKER = "test-worker"
LARGE = {"employee_email": "dev@example.com", "amount_usd": 250, "description": "Conference"}


@pytest.fixture
def executor(db, mock_world):
    settings = Settings(
        mock_world_url=mock_world, url_rewrites=f"http://localhost:9210=>{mock_world}"
    )
    return Executor(db, WORKER, settings=settings, http=HttpClient(5, settings.url_rewrite_pairs))


@pytest.fixture(autouse=True)
def seeded(db):
    with db() as s:
        seed(s)
        s.commit()


def ledger(world):
    return json.load(urllib.request.urlopen(f"{world}/admin/ledger", timeout=5))["entries"]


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


def start(db, workflow_id="wf_expense_approval", body=LARGE):
    with db() as s:
        run = enqueue(s, s.get(Workflow, workflow_id), "manual", body)
        s.commit()
        return run.id


def drive(db, executor, run_id):
    with db() as s:
        if claim.claim(s, WORKER, 120) != run_id:
            return
    executor.process(run_id)


def get_run(db, run_id):
    with db() as s:
        return s.get(Run, run_id)


def steps(db, run_id):
    with db() as s:
        return s.scalars(select(Step).where(Step.run_id == run_id).order_by(Step.sequence)).all()


REFUND_WF = {
    "id": "wf_refund",
    "name": "refund",
    "trigger": {"type": "manual"},
    "entry": "gate",
    "limits": {"max_steps": 10},
    "nodes": [
        {
            "id": "gate",
            "type": "approval",
            "next": "refund",
            "params": {"message": "Refund {{trigger.body.order_id}}?"},
        },
        {
            "id": "refund",
            "type": "order_action",
            "next": "tell",
            "params": {"action": "refund", "order_id": "{{trigger.body.order_id}}"},
        },
        {
            "id": "tell",
            "type": "notify",
            "params": {"channel": "email", "to": "{{trigger.body.email}}", "message": "refunded"},
        },
    ],
}


def test_large_expense_pauses_then_approve_resumes(db, executor, client, mock_world):
    run_id = start(db)
    drive(db, executor, run_id)
    run = get_run(db, run_id)
    assert run.status == "waiting_approval" and run.lease_owner is None

    pending = client.get("/approvals?status=pending").json()["approvals"]
    assert len(pending) == 1
    apr = pending[0]
    assert apr["run_id"] == run_id and apr["workflow_id"] == "wf_expense_approval"
    assert apr["message"] == "Expense of $250 from dev@example.com: Conference"
    assert client.get(f"/runs/{run_id}").json()["steps"][1]["approval_id"] == apr["id"]

    r = client.post(f"/approvals/{apr['id']}/approve")
    assert r.status_code == 200
    assert r.json()["status"] == "approved" and r.json()["decided_by"] == "demo-approver"
    assert r.json()["decided_at"]
    assert get_run(db, run_id).status == "running"

    drive(db, executor, run_id)
    run = get_run(db, run_id)
    assert run.status == "succeeded"
    s = steps(db, run_id)
    assert [x.node_id for x in s] == ["is_large", "finance_gate", "approved_notice"]
    assert s[1].output == {"decision": "approved", "decided_by": "demo-approver"}
    assert [e["action"] for e in ledger(mock_world)] == ["email.send"]
    assert client.get("/approvals?status=pending").json()["approvals"] == []


def test_reject_cancels_run(db, executor, client, mock_world):
    run_id = start(db)
    drive(db, executor, run_id)
    apr_id = client.get("/approvals").json()["approvals"][0]["id"]
    r = client.post(f"/approvals/{apr_id}/reject")
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    run = get_run(db, run_id)
    assert run.status == "cancelled" and run.error["code"] == "approval_rejected"
    assert run.finished_at is not None
    with db() as s:
        assert claim.claim(s, WORKER, 120) is None
    assert ledger(mock_world) == []


@pytest.mark.parametrize("first", ["approve", "reject"])
@pytest.mark.parametrize("second", ["approve", "reject"])
def test_second_decision_409(db, executor, client, first, second):
    run_id = start(db)
    drive(db, executor, run_id)
    apr_id = client.get("/approvals").json()["approvals"][0]["id"]
    assert client.post(f"/approvals/{apr_id}/{first}").status_code == 200
    r = client.post(f"/approvals/{apr_id}/{second}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_already_decided"


def test_unknown_approval_404(client):
    r = client.post("/approvals/apr_nope/approve")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_approved_refund_executes_once_with_key(db, executor, client, mock_world):
    add_workflow(db, REFUND_WF)
    run_id = start(db, "wf_refund", {"order_id": "ord_2002", "email": "arjun@example.com"})
    drive(db, executor, run_id)
    assert ledger(mock_world) == []
    apr_id = client.get("/approvals?status=pending").json()["approvals"][0]["id"]
    client.post(f"/approvals/{apr_id}/approve")
    drive(db, executor, run_id)
    assert get_run(db, run_id).status == "succeeded"
    entries = ledger(mock_world)
    assert [e["action"] for e in entries] == ["order.refund", "email.send"]
    assert entries[0]["idempotency_key"] == f"{run_id}:refund:2"
    refund_step = steps(db, run_id)[1]
    assert refund_step.output["status"] == "refunded" and refund_step.output["reference_id"]


def test_gate_bypass_never_refunds(db, executor, mock_world):
    add_workflow(db, {**REFUND_WF, "id": "wf_bypass", "entry": "refund"})
    run_id = start(db, "wf_bypass", {"order_id": "ord_2002", "email": "a@b.c"})
    drive(db, executor, run_id)
    run = get_run(db, run_id)
    assert run.status == "failed" and run.error["code"] == "approval_required"
    assert ledger(mock_world) == []


def test_rejected_or_pending_approval_does_not_open_gate(db, executor, client, mock_world):
    """Only an *approved* approval satisfies requires_approval."""
    wf = {
        **REFUND_WF,
        "id": "wf_two",
        "entry": "check",
        "nodes": [
            {
                "id": "check",
                "type": "condition",
                "on_true": "refund",
                "on_false": "refund",
                "params": {"left": "a", "op": "equals", "right": "a"},
            },
            *REFUND_WF["nodes"],
        ],
    }
    add_workflow(db, wf)
    run_id = start(db, "wf_two", {"order_id": "ord_2002", "email": "a@b.c"})
    with db() as s:  # a pending approval row exists, but it is not approved
        s.add(
            Approval(
                id="apr_fake000001",
                run_id=run_id,
                node_id="gate",
                step_sequence=99,
                message="m",
                status="pending",
            )
        )
        s.commit()
    drive(db, executor, run_id)
    assert get_run(db, run_id).error["code"] == "approval_required"
    assert ledger(mock_world) == []


def test_approval_step_rerun_does_not_duplicate_approval(db, executor):
    run_id = start(db)
    drive(db, executor, run_id)
    # Simulate a crash before the step was marked waiting: put the step back to running.
    with db() as s:
        s.execute(
            update(Step).where(Step.run_id == run_id, Step.sequence == 2).values(status="running")
        )
        s.execute(update(Run).where(Run.id == run_id).values(status="running"))
        s.commit()
    drive(db, executor, run_id)
    with db() as s:
        approvals = s.scalars(select(Approval).where(Approval.run_id == run_id)).all()
    assert len(approvals) == 1
    assert get_run(db, run_id).status == "waiting_approval"


def test_republish_while_paused_finishes_on_snapshot(db, executor, client, mock_world):
    run_id = start(db)
    drive(db, executor, run_id)
    edited = json.loads(json.dumps(get_run(db, run_id).definition_snapshot))
    for node in edited["nodes"]:
        if node["id"] == "approved_notice":
            node["params"]["subject"] = "CHANGED"
            node["params"]["to"] = "someone-else@example.com"
    assert client.put("/workflows/wf_expense_approval", json=edited).status_code == 200
    assert client.post("/workflows/wf_expense_approval/publish").json()["version"] == 2
    apr_id = client.get("/approvals?status=pending").json()["approvals"][0]["id"]
    client.post(f"/approvals/{apr_id}/approve")
    drive(db, executor, run_id)
    assert get_run(db, run_id).status == "succeeded"
    [email] = ledger(mock_world)
    assert email["payload"]["to"] == "dev@example.com"
    assert email["payload"]["subject"] == "Expense approved"


# ----------------------------------------------------------------- cancel


def test_cancel_queued(db, client):
    run_id = start(db)
    r = client.post(f"/runs/{run_id}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert r.json()["error"]["code"] == "cancelled"


def test_cancel_waiting_approval_closes_pending(db, executor, client):
    run_id = start(db)
    drive(db, executor, run_id)
    r = client.post(f"/runs/{run_id}/cancel")
    assert r.json()["status"] == "cancelled"
    [apr] = client.get("/approvals").json()["approvals"]
    assert apr["status"] == "cancelled"
    assert client.post(f"/approvals/{apr['id']}/approve").status_code == 409
    assert r.json()["steps"][1]["status"] == "failed"


def test_cancel_running_between_steps(db, executor, client):
    add_workflow(
        db,
        {
            "id": "wf_wait",
            "name": "w",
            "trigger": {"type": "manual"},
            "entry": "d",
            "limits": {"max_steps": 5},
            "nodes": [{"id": "d", "type": "delay", "params": {"seconds": 60}}],
        },
    )
    run_id = start(db, "wf_wait", {})
    drive(db, executor, run_id)
    assert get_run(db, run_id).status == "running"
    assert client.post(f"/runs/{run_id}/cancel").json()["status"] == "cancelled"


def test_cancel_with_lease_is_cooperative(db, executor, client):
    run_id = start(db, "wf_runaway", {})
    with db() as s:
        claim.claim(s, WORKER, 120)
    r = client.post(f"/runs/{run_id}/cancel")
    assert r.status_code == 200
    assert r.json()["status"] == "running" and r.json()["cancel_requested"] is True
    executor.process(run_id)
    run = get_run(db, run_id)
    assert run.status == "cancelled" and run.steps_executed == 0


def test_cancel_expired_lease_is_immediate(db, client):
    run_id = start(db, "wf_runaway", {})
    with db() as s:
        claim.claim(s, "dead", 120)
        s.execute(update(Run).values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        s.commit()
    assert client.post(f"/runs/{run_id}/cancel").json()["status"] == "cancelled"


@pytest.mark.parametrize("status", ["succeeded", "failed", "cancelled"])
def test_cancel_terminal_409(db, client, status):
    run_id = start(db)
    with db() as s:
        s.execute(update(Run).values(status=status))
        s.commit()
    r = client.post(f"/runs/{run_id}/cancel")
    assert r.status_code == 409 and r.json()["error"]["code"] == "run_already_terminal"


def test_cancel_unknown_run_404(client):
    assert client.post("/runs/run_nope/cancel").status_code == 404


def _race(db, run_id, apr_id):
    from relay.decisions import cancel, decide
    from relay.errors import ApiError

    barrier = threading.Barrier(2)
    results = {}

    def do(name, fn):
        barrier.wait()
        with db() as s:
            try:
                fn(s)
                results[name] = "ok"
            except ApiError as exc:
                results[name] = exc.code

    threads = [
        threading.Thread(target=do, args=("approve", lambda s: decide(s, apr_id, True, "x"))),
        threading.Thread(target=do, args=("cancel", lambda s: cancel(s, run_id))),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert not any(t.is_alive() for t in threads), "deadlock"
    return results


def test_concurrent_approve_and_cancel_consistent(db, executor):
    for _ in range(5):
        run_id = start(db)
        drive(db, executor, run_id)
        with db() as s:
            apr_id = s.scalar(select(Approval.id).where(Approval.run_id == run_id))
        results = _race(db, run_id, apr_id)
        run = get_run(db, run_id)
        with db() as s:
            apr = s.get(Approval, apr_id)
        # Either order ends cancelled: approve-then-cancel cancels the resumed run;
        # cancel-then-approve closes the approval and the approve gets 409.
        assert results["cancel"] == "ok"
        assert run.status == "cancelled"
        if results["approve"] == "ok":
            assert apr.status == "approved"
        else:
            assert results["approve"] == "approval_already_decided"
            assert apr.status == "cancelled"

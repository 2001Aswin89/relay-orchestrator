import json
import urllib.request
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from relay.adapters.http_client import HttpClient
from relay.config import Settings
from relay.engine import claim
from relay.engine.executor import Executor
from relay.models import Run, Step, Workflow
from relay.runs import enqueue
from relay.seed import seed

WORKER = "test-worker"
SMALL = {"employee_email": "dev@example.com", "amount_usd": 40, "description": "Lunch"}


def world(url, path, body=None):
    req = urllib.request.Request(
        f"{url}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET",
    )
    req.add_header("Content-Type", "application/json")
    return json.load(urllib.request.urlopen(req, timeout=10))


@pytest.fixture(autouse=True)
def seeded(db):
    with db() as s:
        seed(s)
        s.commit()


@pytest.fixture(autouse=True)
def world_ok(mock_world):
    yield
    world(mock_world, "/admin/config", {"mode": "ok", "fail_rate": 0, "latency_ms": 0})


def make_executor(db, mock_world, timeout=5, attempts=5):
    settings = Settings(
        mock_world_url=mock_world,
        url_rewrites=f"http://localhost:9210=>{mock_world}",
        retry_max_attempts=attempts,
        http_timeout_seconds=timeout,
    )
    return Executor(
        db, WORKER, settings=settings, http=HttpClient(timeout, settings.url_rewrite_pairs)
    )


def start(db, workflow_id="wf_expense_approval", body=SMALL):
    with db() as s:
        run = enqueue(s, s.get(Workflow, workflow_id), "webhook", body)
        s.commit()
        return run.id


def pass_once(db, executor, run_id, force_due=True):
    with db() as s:
        if force_due:
            s.execute(update(Run).where(Run.id == run_id).values(available_at=datetime.now(UTC)))
            s.commit()
        assert claim.claim(s, WORKER, 120) == run_id
    executor.process(run_id)
    with db() as s:
        run = s.get(Run, run_id)
        step = s.scalars(
            select(Step).where(Step.run_id == run_id).order_by(Step.sequence.desc())
        ).first()
        return run, step


@pytest.mark.parametrize("config", [{"mode": "down"}, {"fail_rate": 1.0}])
def test_transient_error_schedules_retry_then_succeeds_with_same_key(db, mock_world, config):
    ex = make_executor(db, mock_world)
    run_id = start(db)
    world(mock_world, "/admin/config", config)
    before = datetime.now(UTC)
    run, step = pass_once(db, ex, run_id)
    assert run.status == "running" and run.lease_owner is None
    assert step.node_id == "auto_ok" and step.status == "running" and step.attempt == 1
    assert step.error["retryable"] is True
    assert timedelta(seconds=2) <= run.available_at - before <= timedelta(seconds=3.5)
    key = step.idempotency_key

    run, step = pass_once(db, ex, run_id)
    assert step.attempt == 2 and step.status == "running"
    assert timedelta(seconds=4) <= run.available_at - datetime.now(UTC) + timedelta(seconds=0.5)

    world(mock_world, "/admin/config", {"mode": "ok", "fail_rate": 0})
    run, step = pass_once(db, ex, run_id)
    assert run.status == "succeeded"
    assert step.attempt == 3 and step.idempotency_key == key and step.error is None
    entries = world(mock_world, "/admin/ledger")["entries"]
    executed = [e for e in entries if 200 <= e["status"] < 300]
    assert len(executed) == 1 and executed[0]["idempotency_key"] == key
    assert run.steps_executed == 2


def test_not_yet_due_retry_is_not_claimed(db, mock_world):
    ex = make_executor(db, mock_world)
    run_id = start(db)
    world(mock_world, "/admin/config", {"mode": "down"})
    pass_once(db, ex, run_id)
    with db() as s:
        assert claim.claim(s, WORKER, 120) is None


def test_attempts_exhausted_fails_with_last_error(db, mock_world):
    ex = make_executor(db, mock_world, attempts=3)
    run_id = start(db)
    world(mock_world, "/admin/config", {"mode": "down"})
    for _ in range(3):
        run, step = pass_once(db, ex, run_id)
    assert run.status == "failed"
    assert step.status == "failed" and step.attempt == 3
    assert run.error["code"] == "http_transient_error"
    assert "503" in run.error["message"] and "after 3 attempts" in run.error["message"]


def test_4xx_is_not_retried(db, mock_world):
    ex = make_executor(db, mock_world)
    nodes = [
        {
            "id": "ship",
            "type": "http_request",
            "params": {
                "method": "POST",
                "url": "http://localhost:9210/shipments",
                "body": {"order_id": "ord_nope"},
            },
        }
    ]
    d = {
        "id": "wf_4xx",
        "name": "4xx",
        "trigger": {"type": "manual"},
        "entry": "ship",
        "limits": {"max_steps": 5},
        "nodes": nodes,
    }
    with db() as s:
        s.add(
            Workflow(
                id="wf_4xx",
                name="4xx",
                status="published",
                version=1,
                draft_definition=d,
                published_definition=d,
            )
        )
        s.commit()
    run, step = pass_once(db, ex, start(db, "wf_4xx", {}))
    assert run.status == "failed" and step.attempt == 1
    assert run.error["code"] == "http_client_error"


def test_timeout_is_retried_with_same_key_and_absorbed(db, mock_world):
    ex = make_executor(db, mock_world, timeout=0.5)
    run_id = start(db)
    world(mock_world, "/admin/config", {"latency_ms": 1000})
    run, step = pass_once(db, ex, run_id)
    assert step.status == "running" and step.error["code"] == "http_timeout"
    key = step.idempotency_key
    import time

    time.sleep(1.0)  # the timed-out request finishes inside the mock world
    world(mock_world, "/admin/config", {"latency_ms": 0})
    run, step = pass_once(db, ex, run_id)
    assert run.status == "succeeded" and step.attempt == 2 and step.idempotency_key == key
    entries = world(mock_world, "/admin/ledger")["entries"]
    assert [(e["idempotency_key"], e["replayed"]) for e in entries] == [(key, False), (key, True)]


def test_429_is_retryable(db, mock_world, monkeypatch):
    import httpx

    calls = []

    def handler(request):
        calls.append(request.headers.get("Idempotency-Key"))
        status = 429 if len(calls) == 1 else 200
        return httpx.Response(status, json={"delivered": True, "notification_id": "x"})

    settings = Settings(mock_world_url="http://fake", retry_max_attempts=5)
    ex = Executor(
        db, WORKER, settings=settings, http=HttpClient(1, transport=httpx.MockTransport(handler))
    )
    run_id = start(db)
    run, step = pass_once(db, ex, run_id)
    assert step.status == "running" and step.error["code"] == "http_transient_error"
    run, step = pass_once(db, ex, run_id)
    assert run.status == "succeeded"
    assert calls[0] == calls[1] == step.idempotency_key

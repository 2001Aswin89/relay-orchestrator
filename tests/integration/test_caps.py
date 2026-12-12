import time
from datetime import UTC, datetime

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


def start(db, workflow_id, body=None):
    with db() as s:
        run = enqueue(s, s.get(Workflow, workflow_id), "manual", body or {})
        s.commit()
        return run.id


def run_to_end(db, executor, run_id, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with db() as s:
            run = s.get(Run, run_id)
            if run.status in ("succeeded", "failed", "cancelled", "waiting_approval"):
                return run
            claimed = claim.claim(s, WORKER, 120)
        if claimed == run_id:
            executor.process(run_id)
        else:
            time.sleep(0.1)
    raise AssertionError("run did not finish")


def test_runaway_fails_after_exactly_12_steps(db, executor):
    run = run_to_end(db, executor, start(db, "wf_runaway"))
    assert run.status == "failed"
    assert run.steps_executed == 12
    assert run.error["code"] == "max_steps_exceeded"
    assert run.error["message"].startswith("max_steps cap (12) exceeded")
    with db() as s:
        nodes = s.scalars(select(Step.node_id).where(Step.run_id == run.id).order_by(Step.sequence))
        nodes = list(nodes)
    assert len(nodes) == 12
    assert nodes[:4] == ["check_order", "is_shipped", "hold", "check_order"]


def test_resumed_in_flight_step_is_not_double_counted(db, executor, mock_world):
    """The last allowed step crashed mid-flight: it re-executes instead of hitting the cap."""
    d = {
        "id": "wf_one",
        "name": "one",
        "trigger": {"type": "manual"},
        "entry": "n1",
        "limits": {"max_steps": 1},
        "nodes": [
            {
                "id": "n1",
                "type": "notify",
                "params": {"channel": "chat", "to": "#x", "message": "hi"},
            }
        ],
    }
    with db() as s:
        s.add(
            Workflow(
                id="wf_one",
                name="one",
                status="published",
                version=1,
                draft_definition=d,
                published_definition=d,
            )
        )
        s.commit()
    run_id = start(db, "wf_one")
    with db() as s:
        s.add(
            Step(
                run_id=run_id,
                sequence=1,
                node_id="n1",
                node_type="notify",
                status="running",
                attempt=1,
                idempotency_key=f"{run_id}:n1:1",
            )
        )
        s.execute(update(Run).where(Run.id == run_id).values(status="running", steps_executed=1))
        s.commit()
    run = run_to_end(db, executor, run_id)
    assert run.status == "succeeded" and run.steps_executed == 1


def test_token_budget_exceeded(db, executor):
    d = {
        "id": "wf_tok",
        "name": "tok",
        "trigger": {"type": "manual"},
        "entry": "a",
        "limits": {"max_steps": 10, "max_ai_tokens": 100},
        "nodes": [
            {"id": "a", "type": "delay", "params": {"seconds": 0}, "next": "b"},
            {"id": "b", "type": "delay", "params": {"seconds": 0}},
        ],
    }
    with db() as s:
        s.add(
            Workflow(
                id="wf_tok",
                name="tok",
                status="published",
                version=1,
                draft_definition=d,
                published_definition=d,
            )
        )
        s.commit()
    run_id = start(db, "wf_tok")
    with db() as s:  # as if an AI step had already used 150 tokens
        s.execute(update(Run).where(Run.id == run_id).values(ai_tokens_used=150))
        s.commit()
    run = run_to_end(db, executor, run_id)
    assert run.status == "failed" and run.error["code"] == "token_budget_exceeded"
    assert run.steps_executed == 0


def test_zero_token_budget_does_not_block_deterministic_workflows(db, executor):
    run = run_to_end(
        db,
        executor,
        start(
            db,
            "wf_expense_approval",
            {"employee_email": "a@b.c", "amount_usd": 1, "description": "x"},
        ),
    )
    assert run.status == "succeeded"
    assert run.finished_at <= datetime.now(UTC)

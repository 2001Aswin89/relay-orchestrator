"""Crash recovery: a step left `running` is re-executed with the same row and key;
delays survive restarts with their original resume time."""

import json
import urllib.request
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from relay.adapters.http_client import HttpClient
from relay.config import Settings
from relay.engine import claim
from relay.engine.executor import Executor
from relay.engine.worker import Worker
from relay.models import Run, Step, Workflow
from relay.runs import enqueue
from relay.seed import seed

WORKER = "test-worker"
BODY = {"order_id": "ord_2003", "customer_email": "lena@example.com"}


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


def post(url, body, key=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Idempotency-Key", key)
    return urllib.request.urlopen(req, timeout=5)


def ledger(world):
    return json.load(urllib.request.urlopen(f"{world}/admin/ledger", timeout=5))["entries"]


def start(db, workflow_id="wf_slow_fulfillment", body=BODY):
    with db() as s:
        run = enqueue(s, s.get(Workflow, workflow_id), "manual", body)
        s.commit()
        return run.id


def claim_and_process(db, executor, run_id):
    with db() as s:
        assert claim.claim(s, WORKER, 120) == run_id
    executor.process(run_id)


def steps_of(db, run_id):
    with db() as s:
        return s.scalars(select(Step).where(Step.run_id == run_id).order_by(Step.sequence)).all()


def test_crash_after_side_effect_replays_same_key(db, executor, mock_world):
    """The worker sent the email, then died before saving success."""
    run_id = start(db)
    key = f"{run_id}:confirm:1"
    with db() as s:
        s.add(
            Step(
                run_id=run_id,
                sequence=1,
                node_id="confirm",
                node_type="notify",
                status="running",
                attempt=1,
                idempotency_key=key,
                started_at=datetime.now(UTC),
            )
        )
        s.execute(
            update(Run)
            .where(Run.id == run_id)
            .values(
                status="running",
                steps_executed=1,
                current_node_id="confirm",
                lease_owner="dead-worker",
                lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )
        )
        s.commit()
    post(f"{mock_world}/email/send", {"to": BODY["customer_email"], "message": "first try"}, key)

    # Restart: the new worker clears stale leases, claims, and resumes.
    Worker("new-worker", session_factory=db, executor=executor).startup()
    claim_and_process(db, executor, run_id)

    steps = steps_of(db, run_id)
    assert steps[0].status == "succeeded"
    assert steps[0].attempt == 2 and steps[0].idempotency_key == key
    assert steps[1].node_id == "pack_delay" and steps[1].status == "waiting"
    emails = [e for e in ledger(mock_world) if e["action"] == "email.send"]
    assert [(e["idempotency_key"], e["replayed"]) for e in emails] == [(key, False), (key, True)]
    with db() as s:
        assert s.get(Run, run_id).steps_executed == 2  # re-execution did not count again


def test_crash_before_side_effect_executes_once(db, executor, mock_world):
    """The worker died after committing the step row but before the call left."""
    run_id = start(db)
    key = f"{run_id}:confirm:1"
    with db() as s:
        s.add(
            Step(
                run_id=run_id,
                sequence=1,
                node_id="confirm",
                node_type="notify",
                status="running",
                attempt=1,
                idempotency_key=key,
            )
        )
        s.execute(update(Run).where(Run.id == run_id).values(status="running", steps_executed=1))
        s.commit()
    claim_and_process(db, executor, run_id)
    emails = [e for e in ledger(mock_world) if e["action"] == "email.send"]
    assert [(e["idempotency_key"], e["replayed"]) for e in emails] == [(key, False)]


def test_delay_keeps_resume_time_across_restart(db, executor, mock_world):
    run_id = start(db)
    claim_and_process(db, executor, run_id)
    delay = steps_of(db, run_id)[1]
    assert delay.node_id == "pack_delay" and delay.status == "waiting"
    resume_at = delay.resume_at
    assert timedelta(seconds=19) < resume_at - datetime.now(UTC) <= timedelta(seconds=20)

    # Restart before it is due: the run is not claimable yet.
    Worker("new-worker", session_factory=db, executor=executor).startup()
    with db() as s:
        assert claim.claim(s, WORKER, 120) is None
        # Even if woken early, the original resume time is kept (remaining time only).
        s.execute(update(Run).where(Run.id == run_id).values(available_at=datetime.now(UTC)))
        s.commit()
    claim_and_process(db, executor, run_id)
    delay = steps_of(db, run_id)[1]
    assert delay.status == "waiting" and delay.resume_at == resume_at
    with db() as s:
        assert s.get(Run, run_id).available_at == resume_at

    # Time passes: make it due, and the run completes.
    with db() as s:
        past = datetime.now(UTC) - timedelta(seconds=1)
        s.execute(update(Step).where(Step.id == delay.id).values(resume_at=past))
        s.execute(update(Run).where(Run.id == run_id).values(available_at=past))
        s.commit()
    claim_and_process(db, executor, run_id)
    with db() as s:
        assert s.get(Run, run_id).status == "succeeded"
    actions = [e["action"] for e in ledger(mock_world) if not e["replayed"]]
    assert actions == ["email.send", "shipment.create", "email.send"]


def test_completed_steps_are_never_re_executed(db, executor, mock_world):
    run_id = start(
        db, "wf_expense_approval", {"employee_email": "a@b.c", "amount_usd": 1, "description": "x"}
    )
    claim_and_process(db, executor, run_id)
    # A second pass over a finished run does nothing.
    with db() as s:
        s.execute(update(Run).where(Run.id == run_id).values(lease_owner=WORKER))
        s.commit()
    executor.process(run_id)
    assert len([e for e in ledger(mock_world) if e["action"] == "email.send"]) == 1

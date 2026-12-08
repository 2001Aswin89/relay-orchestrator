import threading
from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from relay.engine import claim
from relay.engine.worker import Worker
from relay.models import Run, WorkerHeartbeat, Workflow

DEF = {
    "id": "wf_c",
    "name": "c",
    "trigger": {"type": "manual"},
    "entry": "n1",
    "limits": {"max_steps": 5},
    "nodes": [{"id": "n1", "type": "delay", "params": {"seconds": 0}}],
}


def make_runs(db, n, **fields):
    with db() as s:
        if s.get(Workflow, "wf_c") is None:
            s.add(
                Workflow(
                    id="wf_c",
                    name="c",
                    draft_definition=DEF,
                    published_definition=DEF,
                    status="published",
                    version=1,
                )
            )
            s.commit()
        ids = [f"run_{i:016x}" for i in range(n)]
        base = datetime.now(UTC) - timedelta(seconds=60)
        for i, rid in enumerate(ids):
            s.add(
                Run(
                    id=rid,
                    workflow_id="wf_c",
                    workflow_version=1,
                    definition_snapshot=DEF,
                    trigger_type="manual",
                    input={},
                    available_at=base + timedelta(seconds=i),
                    **fields,
                )
            )
        s.commit()
    return ids


def test_claim_sets_lease_and_running(db):
    [rid] = make_runs(db, 1)
    with db() as s:
        assert claim.claim(s, "w1", 120) == rid
    with db() as s:
        run = s.get(Run, rid)
        assert run.status == "running" and run.lease_owner == "w1"
        assert run.started_at is not None
        assert run.lease_expires_at > datetime.now(UTC) + timedelta(seconds=100)


def test_claim_order_and_empty_queue(db):
    ids = make_runs(db, 2)
    with db() as s:
        assert claim.claim(s, "w1", 120) == ids[0]
        assert claim.claim(s, "w1", 120) == ids[1]
        assert claim.claim(s, "w1", 120) is None


def test_future_and_terminal_and_waiting_runs_not_claimed(db):
    make_runs(db, 1)
    with db() as s:
        s.execute(update(Run).values(available_at=datetime.now(UTC) + timedelta(minutes=5)))
        s.commit()
    with db() as s:
        assert claim.claim(s, "w1", 120) is None
    for status in ("succeeded", "failed", "cancelled", "waiting_approval"):
        with db() as s:
            s.execute(update(Run).values(status=status, available_at=datetime.now(UTC)))
            s.commit()
            assert claim.claim(s, "w1", 120) is None


def test_held_lease_not_reclaimable_but_expired_is(db):
    [rid] = make_runs(db, 1)
    with db() as s:
        assert claim.claim(s, "w1", 120) == rid
        assert claim.claim(s, "w2", 120) is None
        s.execute(update(Run).values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        s.commit()
        assert claim.claim(s, "w2", 120) == rid
        assert s.get(Run, rid).lease_owner == "w2"


def test_concurrent_claims_never_return_same_run(db):
    make_runs(db, 10)
    claimed: list[str] = []
    lock = threading.Lock()
    barrier = threading.Barrier(8)

    def grab(n):
        barrier.wait()
        with db() as s:
            while (rid := claim.claim(s, f"w{n}", 120)) is not None:
                with lock:
                    claimed.append(rid)

    threads = [threading.Thread(target=grab, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(claimed) == 10
    assert len(set(claimed)) == 10


def test_concurrent_claims_on_single_run(db):
    [rid] = make_runs(db, 1)
    results = []
    barrier = threading.Barrier(6)

    def grab(n):
        barrier.wait()
        with db() as s:
            results.append(claim.claim(s, f"w{n}", 120))

    threads = [threading.Thread(target=grab, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(rid) == 1


def test_renew_and_release_only_by_owner(db):
    [rid] = make_runs(db, 1)
    with db() as s:
        claim.claim(s, "w1", 5)
        assert not claim.renew(s, rid, "w2", 120)
        assert claim.renew(s, rid, "w1", 120)
        assert not claim.release(s, rid, "w2")
        later = datetime.now(UTC) + timedelta(seconds=30)
        assert claim.release(s, rid, "w1", available_at=later)
        run = s.get(Run, rid)
        s.refresh(run)
        assert run.lease_owner is None and run.lease_expires_at is None
        assert abs((run.available_at - later).total_seconds()) < 1


def test_clear_stale_leases(db):
    ids = make_runs(db, 2)
    with db() as s:
        claim.claim(s, "dead-worker", 120)
        claim.claim(s, "dead-worker", 120)
        s.execute(update(Run).where(Run.id == ids[1]).values(status="succeeded"))
        s.commit()
        assert claim.clear_stale_leases(s) == 1
        assert s.get(Run, ids[0]).lease_owner is None


def test_worker_tick_heartbeats_and_executes(db, client):
    [rid] = make_runs(db, 1)
    worker = Worker("test-worker", session_factory=db)
    worker.startup()
    assert worker.tick() == rid
    with db() as s:
        run = s.get(Run, rid)
        assert run.status == "succeeded" and run.lease_owner is None
        assert s.get(WorkerHeartbeat, "test-worker") is not None
    health = client.get("/health").json()
    assert health["worker_last_seen"] is not None

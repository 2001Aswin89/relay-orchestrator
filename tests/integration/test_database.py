import json
import urllib.request

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from relay.models import Run, Workflow
from tests.conftest import truncate_all

EXPECTED_TABLES = {"workflows", "runs", "steps", "approvals", "worker_heartbeats"}


def _workflow(wid: str = "wf_test") -> Workflow:
    definition = {"id": wid, "name": "Test", "nodes": []}
    return Workflow(id=wid, name="Test", draft_definition=definition)


def _run(run_id: str, status: str = "queued") -> Run:
    return Run(
        id=run_id,
        workflow_id="wf_test",
        workflow_version=1,
        definition_snapshot={},
        status=status,
        trigger_type="manual",
    )


def test_migrations_create_all_tables(db_engine):
    tables = set(inspect(db_engine).get_table_names())
    assert EXPECTED_TABLES <= tables
    assert "alembic_version" in tables


def test_unique_constraints_and_claim_index_exist(db_engine):
    insp = inspect(db_engine)
    steps_uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints("steps")}
    approvals_uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints("approvals")}
    run_indexes = {tuple(i["column_names"]) for i in insp.get_indexes("runs")}
    assert ("run_id", "sequence") in steps_uniques
    assert ("run_id", "step_sequence") in approvals_uniques
    assert ("status", "available_at") in run_indexes


def test_all_contract_statuses_accepted(db):
    statuses = ["queued", "running", "waiting_approval", "succeeded", "failed", "cancelled"]
    with db() as s:
        s.add(_workflow())
        s.commit()
        s.add_all(_run(f"run_{i}", st) for i, st in enumerate(statuses))
        s.commit()
        assert s.query(Run).count() == len(statuses)


def test_unknown_run_status_rejected(db):
    with db() as s:
        s.add(_workflow())
        s.commit()
        s.add(_run("run_bad", status="paused"))
        with pytest.raises(IntegrityError):
            s.commit()


def test_truncate_leaves_tables_empty(db, db_engine):
    with db() as s:
        s.add(_workflow())
        s.commit()
        s.add(_run("run_1"))
        s.commit()
    truncate_all(db_engine)
    with db_engine.connect() as conn:
        for table in EXPECTED_TABLES:
            assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0


def test_mock_world_fixture_starts_with_empty_ledger(mock_world):
    req = urllib.request.Request(
        f"{mock_world}/chat/message",
        data=json.dumps({"channel": "#t", "message": "hi"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    urllib.request.urlopen(req, timeout=5)
    ledger = json.load(urllib.request.urlopen(f"{mock_world}/admin/ledger", timeout=5))
    assert ledger["count"] == 1


def test_mock_world_is_reset_between_tests(mock_world):
    ledger = json.load(urllib.request.urlopen(f"{mock_world}/admin/ledger", timeout=5))
    assert ledger["count"] == 0

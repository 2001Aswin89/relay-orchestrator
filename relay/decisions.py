"""Approve, reject and cancel. Lock order everywhere: run row first, then approval
row (review M1), so concurrent decisions cannot deadlock."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from relay.errors import ApiError, not_found
from relay.models import TERMINAL_RUN_STATUSES, Approval, Run, Step
from relay.workflows import iso


def utcnow() -> datetime:
    return datetime.now(UTC)


def approval_view(approval: Approval, workflow_id: str | None) -> dict[str, Any]:
    return {
        "id": approval.id,
        "run_id": approval.run_id,
        "workflow_id": workflow_id,
        "node_id": approval.node_id,
        "step_sequence": approval.step_sequence,
        "message": approval.message,
        "status": approval.status,
        "decided_by": approval.decided_by,
        "decided_at": iso(approval.decided_at),
        "created_at": iso(approval.created_at),
    }


def _lock_pair(session: Session, approval_id: str) -> tuple[Run, Approval]:
    run_id = session.scalar(select(Approval.run_id).where(Approval.id == approval_id))
    if run_id is None:
        raise not_found("approval", approval_id)
    run = session.get(Run, run_id, with_for_update=True, populate_existing=True)
    approval = session.get(Approval, approval_id, with_for_update=True, populate_existing=True)
    if approval.status != "pending":
        raise ApiError(
            409,
            "approval_already_decided",
            f"approval '{approval_id}' is already {approval.status}",
        )
    return run, approval


def decide(session: Session, approval_id: str, approve: bool, decider: str) -> dict[str, Any]:
    run, approval = _lock_pair(session, approval_id)
    now = utcnow()
    decision = "approved" if approve else "rejected"
    approval.status = decision
    approval.decided_by = decider
    approval.decided_at = now
    step = session.scalar(
        select(Step)
        .where(Step.run_id == run.id, Step.sequence == approval.step_sequence)
        .with_for_update()
    )
    if step is not None:
        step.status = "succeeded"
        step.output = {"decision": decision, "decided_by": decider}
        step.finished_at = now
    if approve:
        run.status = "running"
        run.available_at = now
    else:
        run.status = "cancelled"
        run.finished_at = now
        run.error = {
            "code": "approval_rejected",
            "message": f"approval {approval.id} rejected by {decider}",
            "node_id": approval.node_id,
        }
    run.updated_at = now
    session.commit()
    return approval_view(approval, run.workflow_id)


def cancel(session: Session, run_id: str) -> Run:
    run = session.get(Run, run_id, with_for_update=True, populate_existing=True)
    if run is None:
        raise not_found("run", run_id)
    if run.status in TERMINAL_RUN_STATUSES:
        raise ApiError(409, "run_already_terminal", f"run '{run_id}' is already {run.status}")
    now = utcnow()
    if run.status == "running" and run.lease_owner is not None and run.lease_expires_at > now:
        # A worker holds it: cooperative cancel before the next step.
        run.cancel_requested = True
        run.updated_at = now
        session.commit()
        return run
    # queued, waiting_approval, or running between steps (delay or retry pending).
    session.execute(
        update(Approval)
        .where(Approval.run_id == run.id, Approval.status == "pending")
        .values(status="cancelled", decided_at=now)
    )
    session.execute(
        update(Step)
        .where(Step.run_id == run.id, Step.status.in_(("running", "waiting")))
        .values(
            status="failed",
            finished_at=now,
            error={"code": "cancelled", "message": "run cancelled", "retryable": False},
        )
    )
    run.cancel_requested = True
    run.status = "cancelled"
    run.finished_at = now
    run.error = {"code": "cancelled", "message": "run cancelled"}
    run.lease_owner = None
    run.lease_expires_at = None
    run.updated_at = now
    session.commit()
    return run

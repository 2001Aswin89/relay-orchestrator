"""Run queue: claim with FOR UPDATE SKIP LOCKED plus a lease; renew; release.

Each function commits its own transaction.
"""

from datetime import datetime

from sqlalchemy import text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from relay.models import TERMINAL_RUN_STATUSES, Run, WorkerHeartbeat

CLAIM_SQL = text(
    """
    SELECT id FROM runs
    WHERE status IN ('queued', 'running')
      AND available_at <= now()
      AND (lease_expires_at IS NULL OR lease_expires_at < now())
    ORDER BY available_at
    LIMIT 1
    FOR UPDATE SKIP LOCKED
    """
)


def claim(session: Session, worker_id: str, lease_seconds: int) -> str | None:
    run_id = session.execute(CLAIM_SQL).scalar()
    if run_id is None:
        session.rollback()
        return None
    session.execute(
        text(
            """
            UPDATE runs SET
              lease_owner = :worker,
              lease_expires_at = now() + make_interval(secs => :lease),
              status = CASE WHEN status = 'queued' THEN 'running' ELSE status END,
              started_at = COALESCE(started_at, now()),
              updated_at = now()
            WHERE id = :run_id
            """
        ),
        {"worker": worker_id, "lease": lease_seconds, "run_id": run_id},
    )
    session.commit()
    return run_id


def renew(session: Session, run_id: str, worker_id: str, lease_seconds: int) -> bool:
    """Extends the lease if this worker still holds it."""
    result = session.execute(
        text(
            """
            UPDATE runs SET lease_expires_at = now() + make_interval(secs => :lease),
                            updated_at = now()
            WHERE id = :run_id AND lease_owner = :worker
            """
        ),
        {"worker": worker_id, "lease": lease_seconds, "run_id": run_id},
    )
    session.commit()
    return result.rowcount == 1


def release(
    session: Session, run_id: str, worker_id: str, available_at: datetime | None = None
) -> bool:
    values: dict = {"lease_owner": None, "lease_expires_at": None}
    if available_at is not None:
        values["available_at"] = available_at
    result = session.execute(
        update(Run).where(Run.id == run_id, Run.lease_owner == worker_id).values(**values)
    )
    session.commit()
    return result.rowcount == 1


def clear_stale_leases(session: Session) -> int:
    """On worker start (single-worker assumption): drop every lease on non-terminal runs."""
    result = session.execute(
        update(Run)
        .where(Run.status.not_in(TERMINAL_RUN_STATUSES), Run.lease_owner.is_not(None))
        .values(lease_owner=None, lease_expires_at=None)
    )
    session.commit()
    return result.rowcount


def heartbeat(session: Session, worker_id: str) -> None:
    stmt = insert(WorkerHeartbeat).values(worker_id=worker_id)
    stmt = stmt.on_conflict_do_update(
        index_elements=["worker_id"], set_={"last_seen": text("now()")}
    )
    session.execute(stmt)
    session.commit()

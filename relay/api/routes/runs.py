from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.api.deps import get_db
from relay.auth import require_token
from relay.decisions import cancel
from relay.errors import ApiError, not_found
from relay.models import RUN_STATUSES, Run
from relay.runs import run_detail, run_summary

router = APIRouter(dependencies=[Depends(require_token)])


@router.get("/runs")
def list_runs(
    workflow_id: str | None = None,
    status: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    session: Session = Depends(get_db),
) -> dict:
    query = select(Run).order_by(Run.created_at.desc(), Run.id.desc()).limit(limit)
    if workflow_id:
        query = query.where(Run.workflow_id == workflow_id)
    if status:
        if status not in RUN_STATUSES:
            raise ApiError(
                422, "invalid_request", f"status must be one of {', '.join(RUN_STATUSES)}"
            )
        query = query.where(Run.status == status)
    return {"runs": [run_summary(r) for r in session.scalars(query)]}


@router.get("/runs/{run_id}")
def get_run(run_id: str, session: Session = Depends(get_db)) -> dict:
    run = session.get(Run, run_id)
    if run is None:
        raise not_found("run", run_id)
    return run_detail(session, run)


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str, session: Session = Depends(get_db)) -> dict:
    run = cancel(session, run_id)
    return run_detail(session, run)

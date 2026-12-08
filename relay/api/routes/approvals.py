from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.api.deps import get_db
from relay.auth import require_token
from relay.config import get_settings
from relay.decisions import approval_view, decide
from relay.errors import ApiError
from relay.models import APPROVAL_STATUSES, Approval, Run

router = APIRouter(dependencies=[Depends(require_token)])


@router.get("/approvals")
def list_approvals(status: str | None = None, session: Session = Depends(get_db)) -> dict:
    query = (
        select(Approval, Run.workflow_id)
        .join(Run, Run.id == Approval.run_id)
        .order_by(Approval.created_at.desc(), Approval.id)
    )
    if status:
        if status not in APPROVAL_STATUSES:
            allowed = ", ".join(APPROVAL_STATUSES)
            raise ApiError(422, "invalid_request", f"status must be one of {allowed}")
        query = query.where(Approval.status == status)
    return {"approvals": [approval_view(a, wid) for a, wid in session.execute(query)]}


@router.post("/approvals/{approval_id}/approve")
def approve(approval_id: str, session: Session = Depends(get_db)) -> dict:
    return decide(session, approval_id, True, get_settings().approval_decider)


@router.post("/approvals/{approval_id}/reject")
def reject(approval_id: str, session: Session = Depends(get_db)) -> dict:
    return decide(session, approval_id, False, get_settings().approval_decider)

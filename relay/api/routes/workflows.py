from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from relay import workflows as wf
from relay.api.deps import get_db
from relay.auth import require_token
from relay.errors import ApiError, not_found
from relay.models import Workflow
from relay.rules.validator import Problem, structural_problems, validate_definition

router = APIRouter(dependencies=[Depends(require_token)])


def _reject(problems: list[Problem], status: int = 422) -> ApiError:
    first = problems[0]
    return ApiError(status, first.code, first.message, [p.to_dict() for p in problems])


def _load(session: Session, workflow_id: str, lock: bool = False) -> Workflow:
    workflow = (
        wf.get_for_update(session, workflow_id) if lock else session.get(Workflow, workflow_id)
    )
    if workflow is None:
        raise not_found("workflow", workflow_id)
    return workflow


@router.get("/workflows")
def list_workflows(session: Session = Depends(get_db)) -> dict:
    rows = session.scalars(select(Workflow).order_by(Workflow.id)).all()
    return {"workflows": [wf.summary(w) for w in rows]}


@router.get("/workflows/{workflow_id}")
def get_workflow(workflow_id: str, session: Session = Depends(get_db)) -> dict:
    return wf.detail(_load(session, workflow_id))


@router.post("/workflows", status_code=201)
def create_workflow(
    definition: dict[str, Any] = Body(...), session: Session = Depends(get_db)
) -> JSONResponse:
    problems = structural_problems(definition)
    if problems:
        raise _reject(problems)
    if session.get(Workflow, definition["id"]) is not None:
        raise ApiError(409, "workflow_exists", f"workflow '{definition['id']}' already exists")
    workflow = wf.new_draft(definition)
    session.add(workflow)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ApiError(
            409, "workflow_exists", f"workflow '{definition['id']}' already exists"
        ) from None
    session.refresh(workflow)
    return JSONResponse(wf.detail(workflow), status_code=201)


@router.put("/workflows/{workflow_id}")
def update_workflow(
    workflow_id: str,
    definition: dict[str, Any] = Body(...),
    session: Session = Depends(get_db),
) -> dict:
    problems = structural_problems(definition)
    if problems:
        raise _reject(problems)
    if definition["id"] != workflow_id:
        raise ApiError(
            422, "invalid_request", "definition id must match the workflow id in the path"
        )
    workflow = _load(session, workflow_id, lock=True)
    wf.update_draft(workflow, definition)
    session.commit()
    return wf.detail(workflow)


@router.post("/workflows/{workflow_id}/publish")
def publish_workflow(workflow_id: str, session: Session = Depends(get_db)) -> dict:
    workflow = _load(session, workflow_id, lock=True)
    result = validate_definition(workflow.draft_definition)
    if not result.ok:
        session.rollback()
        raise _reject(result.errors)
    wf.publish(workflow)
    session.commit()
    return {**wf.detail(workflow), "warnings": [w.to_dict() for w in result.warnings]}

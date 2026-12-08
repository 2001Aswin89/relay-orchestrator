import json
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from relay.api.deps import get_db
from relay.auth import constant_time_equals, require_token
from relay.errors import ApiError, not_found
from relay.models import Workflow
from relay.runs import enqueue

router = APIRouter()


async def _json_body(request: Request, *, required: bool) -> Any:
    raw = await request.body()
    if not raw.strip():
        if required:
            raise ApiError(422, "invalid_request", "request body must be a JSON object")
        return None
    try:
        return json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise ApiError(422, "invalid_request", "request body is not valid JSON") from None


def _published(session: Session, workflow_id: str) -> Workflow:
    workflow = session.get(Workflow, workflow_id)
    if workflow is None:
        raise not_found("workflow", workflow_id)
    if workflow.published_definition is None:
        raise ApiError(
            409, "workflow_not_published", f"workflow '{workflow_id}' has no published version"
        )
    return workflow


def _queued(run_id: str) -> JSONResponse:
    return JSONResponse({"run_id": run_id, "status": "queued"}, status_code=202)


@router.post("/workflows/{workflow_id}/trigger", dependencies=[Depends(require_token)])
async def trigger_workflow(
    workflow_id: str, request: Request, session: Session = Depends(get_db)
) -> JSONResponse:
    body = await _json_body(request, required=False)
    if body is None:
        body = {}
    if not isinstance(body, dict):
        raise ApiError(422, "invalid_request", 'body must be {"input": {...}}')
    run_input = body.get("input", {})
    if run_input is None:
        run_input = {}
    if not isinstance(run_input, dict):
        raise ApiError(422, "invalid_request", "input must be a JSON object")
    workflow = _published(session, workflow_id)
    run = enqueue(session, workflow, "manual", run_input)
    session.commit()
    return _queued(run.id)


@router.post("/hooks/{workflow_id}")
async def webhook(
    workflow_id: str, request: Request, session: Session = Depends(get_db)
) -> JSONResponse:
    workflow = _published(session, workflow_id)
    trigger = workflow.published_definition.get("trigger") or {}
    if trigger.get("type") != "webhook":
        raise ApiError(
            409, "trigger_type_mismatch", f"workflow '{workflow_id}' is not webhook-triggered"
        )
    provided = request.headers.get("x-relay-secret", "")
    expected = str(trigger.get("secret") or "")
    if not provided or not expected or not constant_time_equals(provided, expected):
        raise ApiError(401, "invalid_webhook_secret", "missing or invalid X-Relay-Secret")
    body = await _json_body(request, required=True)
    if not isinstance(body, dict):
        raise ApiError(422, "invalid_request", "webhook body must be a JSON object")
    run = enqueue(session, workflow, "webhook", body)
    session.commit()
    return _queued(run.id)

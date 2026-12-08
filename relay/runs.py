"""Run creation (enqueue) and trace serialization."""

import secrets
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.config import get_settings
from relay.masking import mask_definition, mask_values
from relay.models import Approval, Run, Step, Workflow
from relay.workflows import iso


def new_run_id() -> str:
    return f"run_{secrets.token_hex(8)}"


def new_approval_id() -> str:
    return f"apr_{secrets.token_hex(6)}"


def enqueue(session: Session, workflow: Workflow, trigger_type: str, body: dict) -> Run:
    """Snapshots the published definition and queues a run. Caller commits."""
    run = Run(
        id=new_run_id(),
        workflow_id=workflow.id,
        workflow_version=workflow.version,
        definition_snapshot=workflow.published_definition,
        status="queued",
        trigger_type=trigger_type,
        input=body,
    )
    session.add(run)
    return run


def secrets_for(run: Run) -> list[str]:
    trigger = (run.definition_snapshot or {}).get("trigger") or {}
    values = [trigger.get("secret") or "", get_settings().ai_api_key.get_secret_value()]
    return [v for v in values if isinstance(v, str) and len(v) >= 4]


def run_summary(run: Run) -> dict[str, Any]:
    return {
        "id": run.id,
        "run_id": run.id,
        "workflow_id": run.workflow_id,
        "workflow_version": run.workflow_version,
        "status": run.status,
        "trigger_type": run.trigger_type,
        "current_node_id": run.current_node_id,
        "steps_executed": run.steps_executed,
        "ai_tokens_used": run.ai_tokens_used,
        "error": run.error,
        "created_at": iso(run.created_at),
        "started_at": iso(run.started_at),
        "finished_at": iso(run.finished_at),
    }


def step_view(step: Step, approval_id: str | None) -> dict[str, Any]:
    tokens = None
    if step.tokens_prompt is not None or step.tokens_completion is not None:
        tokens = {"prompt": step.tokens_prompt or 0, "completion": step.tokens_completion or 0}
    return {
        "sequence": step.sequence,
        "node_id": step.node_id,
        "type": step.node_type,
        "status": step.status,
        "attempt": step.attempt,
        "input": step.resolved_input,
        "output": step.output,
        "error": step.error,
        "tokens": tokens,
        "ai_attempts": step.ai_attempts,
        "idempotency_key": step.idempotency_key,
        "resume_at": iso(step.resume_at),
        "started_at": iso(step.started_at),
        "finished_at": iso(step.finished_at),
        "duration_ms": step.duration_ms,
        "approval_id": approval_id,
    }


def run_detail(session: Session, run: Run) -> dict[str, Any]:
    steps = session.scalars(select(Step).where(Step.run_id == run.id).order_by(Step.sequence))
    approvals = {
        a.step_sequence: a.id
        for a in session.scalars(select(Approval).where(Approval.run_id == run.id))
    }
    body = {
        **run_summary(run),
        "input": run.input,
        "cancel_requested": run.cancel_requested,
        "available_at": iso(run.available_at),
        "definition_snapshot": mask_definition(run.definition_snapshot),
        "steps": [step_view(s, approvals.get(s.sequence)) for s in steps],
    }
    return mask_values(body, secrets_for(run))

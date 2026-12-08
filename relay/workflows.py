"""Workflow lifecycle: draft, publish, serialize. Shared by the API and the seed loader."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from relay.masking import mask_definition
from relay.models import Workflow


def now() -> datetime:
    return datetime.now(UTC)


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def new_draft(definition: dict[str, Any]) -> Workflow:
    return Workflow(
        id=definition["id"],
        name=definition.get("name", ""),
        description=definition.get("description"),
        status="draft",
        draft_definition=definition,
        published_definition=None,
        version=0,
        has_unpublished_changes=True,
    )


def publish(workflow: Workflow) -> None:
    stamp = now()
    workflow.published_definition = workflow.draft_definition
    workflow.version += 1
    workflow.status = "published"
    workflow.has_unpublished_changes = False
    workflow.published_at = stamp
    workflow.updated_at = stamp


def update_draft(workflow: Workflow, definition: dict[str, Any]) -> None:
    workflow.draft_definition = definition
    workflow.name = definition.get("name", workflow.name)
    workflow.description = definition.get("description")
    workflow.has_unpublished_changes = definition != workflow.published_definition
    workflow.updated_at = now()


def trigger_type(workflow: Workflow) -> str | None:
    definition = workflow.published_definition or workflow.draft_definition
    trigger = definition.get("trigger") if isinstance(definition, dict) else None
    return trigger.get("type") if isinstance(trigger, dict) else None


def summary(workflow: Workflow) -> dict[str, Any]:
    return {
        "id": workflow.id,
        "name": workflow.name,
        "description": workflow.description,
        "status": workflow.status,
        "version": workflow.version,
        "trigger_type": trigger_type(workflow),
        "has_unpublished_changes": workflow.has_unpublished_changes,
        "created_at": iso(workflow.created_at),
        "updated_at": iso(workflow.updated_at),
        "published_at": iso(workflow.published_at),
    }


def detail(workflow: Workflow) -> dict[str, Any]:
    return {
        **summary(workflow),
        "draft_definition": mask_definition(workflow.draft_definition),
        "published_definition": mask_definition(workflow.published_definition),
    }


def get_for_update(session: Session, workflow_id: str) -> Workflow | None:
    return session.get(Workflow, workflow_id, with_for_update=True)

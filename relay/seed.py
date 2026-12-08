"""Loads the provided seed workflows as published version 1. Inserts missing ones only."""

import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from relay.db import session_scope
from relay.models import Workflow
from relay.rules.catalog import DATA_DIR
from relay.rules.validator import validate_definition
from relay.workflows import now

log = logging.getLogger("relay.seed")
SEED_FILES = [
    DATA_DIR / "seed_workflows.json",
    DATA_DIR.parent / "demo" / "extra_workflows.json",  # our own demo data
]


def load_definitions(paths: list[Path] = SEED_FILES) -> list[dict[str, Any]]:
    definitions: list[dict[str, Any]] = []
    for path in paths:
        if path.exists():
            definitions += json.loads(path.read_text(encoding="utf-8"))["workflows"]
    return definitions


def seed(session: Session, definitions: list[dict[str, Any]] | None = None) -> list[str]:
    """Returns the IDs inserted. Existing workflows are left untouched."""
    inserted = []
    for definition in definitions if definitions is not None else load_definitions():
        result = validate_definition(definition)
        if not result.ok:
            raise ValueError(f"seed workflow {definition.get('id')} is invalid: {result.errors}")
        stamp = now()
        stmt = (
            insert(Workflow)
            .values(
                id=definition["id"],
                name=definition.get("name", ""),
                description=definition.get("description"),
                status="published",
                draft_definition=definition,
                published_definition=definition,
                version=1,
                has_unpublished_changes=False,
                created_at=stamp,
                updated_at=stamp,
                published_at=stamp,
            )
            .on_conflict_do_nothing(index_elements=["id"])
            .returning(Workflow.id)
        )
        if session.execute(stmt).scalar() is not None:
            inserted.append(definition["id"])
    return inserted


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    with session_scope() as session:
        inserted = seed(session)
    log.info("seeded %d workflow(s): %s", len(inserted), ", ".join(inserted) or "none new")


if __name__ == "__main__":
    main()

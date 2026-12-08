"""Relay HTTP API (FastAPI). All routes at the root; see docs/PLAN.md API specification."""

from fastapi import Depends, FastAPI
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from relay.api.deps import get_db
from relay.api.routes import approvals, console, runs, triggers, workflows
from relay.errors import install_error_handlers
from relay.models import WorkerHeartbeat

app = FastAPI(title="Relay", version="0.1.0")
install_error_handlers(app)
app.include_router(workflows.router)
app.include_router(triggers.router)
app.include_router(runs.router)
app.include_router(approvals.router)
app.include_router(console.router)


@app.get("/health")
def health(session: Session = Depends(get_db)) -> dict:
    session.execute(text("SELECT 1"))
    last_seen = session.scalar(
        select(WorkerHeartbeat.last_seen).order_by(WorkerHeartbeat.last_seen.desc()).limit(1)
    )
    return {"status": "ok", "worker_last_seen": last_seen.isoformat() if last_seen else None}

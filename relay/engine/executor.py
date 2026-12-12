"""The processing loop for one claimed run (docs/PLAN.md, Engine design).

Every decision is derived from persisted rows, so a restart at any point resumes
correctly. Persist, then act; persist, then advance. Lock order: run row first,
then any approval row.
"""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import exists, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from relay.adapters.ai.base import AIAdapter
from relay.adapters.ai.factory import build_adapter
from relay.adapters.http_client import HttpClient, get_http_client
from relay.config import Settings, get_settings
from relay.engine.context import RunContext, TemplateError
from relay.engine.errors import ApprovalSignal, DelaySignal, StepCall, StepError, Success
from relay.engine.handlers import HANDLERS
from relay.engine.retry import backoff_seconds, should_retry
from relay.masking import mask_values
from relay.models import Approval, Run, Step
from relay.rules.catalog import Catalog, get_catalog
from relay.runs import new_approval_id, secrets_for

log = logging.getLogger("relay.executor")


def utcnow() -> datetime:
    return datetime.now(UTC)


class Deps:
    """What handlers may use. The AI adapter is built on first use, so a worker
    without AI configuration still runs deterministic workflows."""

    def __init__(self, http: HttpClient, settings: Settings, ai: AIAdapter | None = None):
        self.http = http
        self.settings = settings
        self.mock_world_url = settings.mock_world_url
        self._ai = ai
        self.renew_lease: Callable[[], bool] | None = None

    @property
    def ai(self) -> AIAdapter:
        if self._ai is None:
            try:
                self._ai = build_adapter(self.settings)
            except ValueError as exc:
                raise StepError("ai_not_configured", str(exc)) from None
        return self._ai


class Executor:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        worker_id: str,
        *,
        settings: Settings | None = None,
        http: HttpClient | None = None,
        catalog: Catalog | None = None,
        ai: AIAdapter | None = None,
    ):
        self.sf = session_factory
        self.worker_id = worker_id
        self.settings = settings or get_settings()
        self.catalog = catalog or get_catalog()
        self.deps = Deps(http=http or get_http_client(), settings=self.settings, ai=ai)

    # ---------------------------------------------------------------- loop

    def process(self, run_id: str, max_passes: int = 10_000) -> None:
        """Runs passes until the run is released, terminal, or the lease is lost."""
        for _ in range(max_passes):
            step_id = self._advance(run_id)
            if step_id is None:
                return
            if not self._execute(run_id, step_id):
                return
        log.warning("run %s hit the executor pass limit; releasing", run_id)
        with self.sf() as s:
            self._release(s, run_id)
            s.commit()

    def _lock_run(self, s: Session, run_id: str) -> Run | None:
        run = s.get(Run, run_id, with_for_update=True, populate_existing=True)
        if run is None or run.lease_owner != self.worker_id or run.status != "running":
            return None
        run.lease_expires_at = utcnow() + timedelta(seconds=self.settings.lease_seconds)
        run.updated_at = utcnow()
        return run

    def _advance(self, run_id: str) -> int | None:
        """Decides what comes next. Returns the id of a step to execute, or None to stop."""
        with self.sf() as s:
            run = self._lock_run(s, run_id)
            if run is None:
                s.rollback()
                return None

            if run.cancel_requested:
                self._finish(s, run, "cancelled", {"code": "cancelled", "message": "run cancelled"})
                s.commit()
                return None

            nodes = {n["id"]: n for n in run.definition_snapshot.get("nodes", [])}
            last = s.scalars(
                select(Step).where(Step.run_id == run.id).order_by(Step.sequence.desc()).limit(1)
            ).first()

            if last is None:
                next_id = run.definition_snapshot.get("entry")
            elif last.status == "running":
                s.commit()  # lease renewed; re-execute the same step row and key
                return last.id
            elif last.status == "waiting":
                if last.node_type == "delay":
                    if last.resume_at and last.resume_at <= utcnow():
                        self._succeed_step(last, {})
                        s.commit()
                        return self._advance(run_id)
                    self._release(s, run_id, available_at=last.resume_at)
                    s.commit()
                    return None
                # An approval still waiting: park the run again.
                run.status = "waiting_approval"
                self._release(s, run_id)
                s.commit()
                return None
            elif last.status == "failed":
                if run.status != "failed":
                    self._finish(s, run, "failed", last.error or {"code": "step_failed"})
                s.commit()
                return None
            else:  # succeeded
                next_id = self._next_node(nodes.get(last.node_id, {}), last)
                if next_id is None:
                    self._finish(s, run, "succeeded", None)
                    s.commit()
                    return None

            node = nodes.get(next_id)
            if node is None:
                self._finish(
                    s,
                    run,
                    "failed",
                    {"code": "invalid_reference", "message": f"node '{next_id}' not found"},
                )
                s.commit()
                return None

            cap = self._cap_exceeded(run, next_id)
            if cap is not None:
                self._finish(s, run, "failed", cap)
                s.commit()
                return None

            sequence = run.steps_executed + 1
            spec = self.catalog.node(node.get("type", ""))
            step = Step(
                run_id=run.id,
                sequence=sequence,
                node_id=next_id,
                node_type=node.get("type", ""),
                status="running",
                attempt=0,
                idempotency_key=(
                    f"{run.id}:{next_id}:{sequence}" if spec and spec.side_effect else None
                ),
            )
            s.add(step)
            run.steps_executed = sequence
            run.current_node_id = next_id
            s.commit()
            return step.id

    def _execute(self, run_id: str, step_id: int) -> bool:
        """Executes one step row. Returns True to continue the loop."""
        with self.sf() as s:
            run = self._lock_run(s, run_id)
            if run is None:
                s.rollback()
                return False
            step = s.get(Step, step_id, with_for_update=True)
            node = next(
                (n for n in run.definition_snapshot["nodes"] if n["id"] == step.node_id), {}
            )
            spec = self.catalog.node(step.node_type)
            secrets = secrets_for(run)

            steps = s.scalars(select(Step).where(Step.run_id == run.id)).all()
            context = RunContext.from_steps(run.input, steps)
            try:
                params = context.resolve_params(node.get("params") or {}, spec)
            except TemplateError as exc:
                self._fail(s, run, step, StepError(exc.code, exc.message), secrets)
                s.commit()
                return False

            step.resolved_input = mask_values(params, secrets)
            if spec and spec.requires_approval and not self._has_approval(s, run.id):
                self._fail(
                    s,
                    run,
                    step,
                    StepError(
                        "approval_required",
                        f"'{step.node_id}' requires an approved approval earlier in the run",
                    ),
                    secrets,
                )
                s.commit()
                return False
            if spec is None or step.node_type not in HANDLERS:
                self._fail(
                    s,
                    run,
                    step,
                    StepError("unsupported_node_type", f"no handler for '{step.node_type}'"),
                    secrets,
                )
                s.commit()
                return False

            step.attempt += 1
            step.started_at = step.started_at or utcnow()
            call = StepCall(
                run_id=run.id, node=node, params=params, idempotency_key=step.idempotency_key
            )
            s.commit()  # attempt and key are durable before any external call

        self.deps.renew_lease = lambda: self._renew(run_id)
        started = time.monotonic()
        try:
            outcome = HANDLERS[step.node_type](call, self.deps)
            error = None
        except StepError as exc:
            outcome, error = None, exc
        except Exception as exc:  # a handler bug must fail the step, not the engine
            log.exception("handler %s crashed", step.node_type)
            outcome, error = None, StepError("handler_error", f"{type(exc).__name__}")
        elapsed_ms = int((time.monotonic() - started) * 1000)

        with self.sf() as s:
            run = self._lock_run(s, run_id)
            if run is None:
                s.rollback()
                return False
            step = s.get(Step, step_id, with_for_update=True)
            secrets = secrets_for(run)
            step.duration_ms = (step.duration_ms or 0) + elapsed_ms

            if error is not None:
                self._record_ai_usage(run, step, error.details, secrets)
                if should_retry(error.retryable, step.attempt, self.settings.retry_max_attempts):
                    delay = backoff_seconds(
                        step.attempt,
                        self.settings.retry_base_seconds,
                        self.settings.retry_max_seconds,
                    )
                    step.error = mask_values(error.to_dict(), secrets)  # step stays running
                    self._release(s, run.id, available_at=utcnow() + timedelta(seconds=delay))
                    s.commit()
                    log.info(
                        "run %s step %s attempt %d failed (%s); retry in %.1fs",
                        run.id,
                        step.node_id,
                        step.attempt,
                        error.code,
                        delay,
                    )
                    return False
                if error.retryable:
                    error = StepError(
                        error.code,
                        f"{error.message} (gave up after {step.attempt} attempts)",
                        retryable=True,
                    )
                self._fail(s, run, step, error, secrets)
                s.commit()
                return False

            if isinstance(outcome, Success):
                self._succeed_step(step, mask_values(outcome.output, secrets))
                if outcome.ai_attempts is not None:
                    self._record_ai_usage(
                        run,
                        step,
                        {
                            "ai_attempts": outcome.ai_attempts,
                            "tokens_prompt": outcome.tokens_prompt,
                            "tokens_completion": outcome.tokens_completion,
                        },
                        secrets,
                    )
                s.commit()
                return True

            if isinstance(outcome, DelaySignal):
                if step.resume_at is None:
                    step.resume_at = utcnow() + timedelta(seconds=outcome.seconds)
                step.status = "waiting"
                if step.resume_at <= utcnow():
                    self._succeed_step(step, {})
                    s.commit()
                    return True
                self._release(s, run.id, available_at=step.resume_at)
                s.commit()
                return False

            if isinstance(outcome, ApprovalSignal):
                # One transaction: approval row (unique on run + sequence, so a re-run
                # cannot duplicate it), step waiting, run parked.
                s.execute(
                    pg_insert(Approval)
                    .values(
                        id=new_approval_id(),
                        run_id=run.id,
                        node_id=step.node_id,
                        step_sequence=step.sequence,
                        message=mask_values(outcome.message, secrets),
                        status="pending",
                    )
                    .on_conflict_do_nothing(index_elements=["run_id", "step_sequence"])
                )
                step.status = "waiting"
                run.status = "waiting_approval"
                self._release(s, run.id)
                s.commit()
                return False

            self._fail(s, run, step, StepError("handler_error", "unknown handler outcome"), secrets)
            s.commit()
            return False

    # ------------------------------------------------------------- helpers

    def _renew(self, run_id: str) -> bool:
        """Extends the lease (called before each model call)."""
        with self.sf() as s:
            result = s.execute(
                update(Run)
                .where(Run.id == run_id, Run.lease_owner == self.worker_id)
                .values(lease_expires_at=utcnow() + timedelta(seconds=self.settings.lease_seconds))
            )
            s.commit()
            return result.rowcount == 1

    @staticmethod
    def _record_ai_usage(run: Run, step: Step, details: dict, secrets: list[str]) -> None:
        """Keeps AI calls and tokens in the trace even when the step fails."""
        if "ai_attempts" not in details:
            return
        prompt = int(details.get("tokens_prompt") or 0)
        completion = int(details.get("tokens_completion") or 0)
        step.ai_attempts = mask_values((step.ai_attempts or []) + details["ai_attempts"], secrets)
        step.tokens_prompt = (step.tokens_prompt or 0) + prompt
        step.tokens_completion = (step.tokens_completion or 0) + completion
        run.ai_tokens_used += prompt + completion

    @staticmethod
    def _cap_exceeded(run: Run, next_id: str) -> dict[str, Any] | None:
        """Checked before each new step; re-running a crashed step never counts again."""
        limits = run.definition_snapshot.get("limits") or {}
        max_steps = limits.get("max_steps")
        if isinstance(max_steps, int) and max_steps > 0 and run.steps_executed >= max_steps:
            return {
                "code": "max_steps_exceeded",
                "message": f"max_steps cap ({max_steps}) exceeded before node {next_id}",
                "node_id": next_id,
            }
        budget = limits.get("max_ai_tokens")
        if isinstance(budget, int | float) and run.ai_tokens_used > budget:
            return {
                "code": "token_budget_exceeded",
                "message": (
                    f"max_ai_tokens cap ({budget}) exceeded: {run.ai_tokens_used} tokens used"
                    f" before node {next_id}"
                ),
                "node_id": next_id,
            }
        return None

    @staticmethod
    def _next_node(node: dict[str, Any], step: Step) -> str | None:
        if node.get("type") == "condition":
            result = (step.output or {}).get("result")
            return node.get("on_true") if result else node.get("on_false")
        return node.get("next")

    @staticmethod
    def _has_approval(s: Session, run_id: str) -> bool:
        return s.scalar(
            select(exists().where(Approval.run_id == run_id, Approval.status == "approved"))
        )

    @staticmethod
    def _succeed_step(step: Step, output: Any) -> None:
        step.status = "succeeded"
        step.output = output
        step.error = None
        step.finished_at = utcnow()

    def _fail(self, s: Session, run: Run, step: Step, error: StepError, secrets: list[str]) -> None:
        step.status = "failed"
        step.error = mask_values(error.to_dict(), secrets)
        step.finished_at = utcnow()
        self._finish(
            s,
            run,
            "failed",
            mask_values(
                {"code": error.code, "message": error.message, "node_id": step.node_id}, secrets
            ),
        )

    def _finish(self, s: Session, run: Run, status: str, error: dict | None) -> None:
        run.status = status
        run.error = error
        run.finished_at = utcnow()
        run.lease_owner = None
        run.lease_expires_at = None
        if status == "cancelled":
            s.execute(
                update(Approval)
                .where(Approval.run_id == run.id, Approval.status == "pending")
                .values(status="cancelled", decided_at=utcnow())
            )

    def _release(self, s: Session, run_id: str, available_at: datetime | None = None) -> None:
        values: dict[str, Any] = {"lease_owner": None, "lease_expires_at": None}
        if available_at is not None:
            values["available_at"] = available_at
        s.execute(
            update(Run).where(Run.id == run_id, Run.lease_owner == self.worker_id).values(**values)
        )

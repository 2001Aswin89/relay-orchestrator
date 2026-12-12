# Architecture

## Components

| Component | Code | Role |
|---|---|---|
| API | `relay/api/` (FastAPI, sync) | Workflow CRUD and publish, triggers (enqueue only), run traces, approvals, cancel, console static files |
| Worker | `relay/engine/worker.py` | Polls the `runs` table, claims one run with a lease, hands it to the executor, writes a heartbeat |
| Executor | `relay/engine/executor.py` | The engine loop: create step → act → record → advance |
| Handlers | `relay/engine/handlers/` | One per node type: `condition`, `http_request`, `notify`, `order_action`, `delay`, `approval`, `ai` |
| Rules | `relay/rules/` | Node catalog (from `data/node_catalog.json`), structural and publish validation, graph checks, condition evaluation |
| Adapters | `relay/adapters/` | HTTP client (URL rewrites, error classification) and AI adapters (`fake`, `openai_compatible`) |
| Database | PostgreSQL 16, SQLAlchemy 2, Alembic | State and queue |
| Console | `console/` (React 19, Vite, TypeScript) | Built into the API image and served at `/console` |
| Mock world | `scripts/mock_world.py` (provided) | Orders, email, chat and a ledger of every call, with `Idempotency-Key` replay |

Compose services: `postgres`, `mockworld`, `init` (migrate + seed, then exits), `api`, `worker`,
plus `dev` (tests, lint) and `tools` (drills; has the Docker CLI) under the `tools` profile.

## Data model

| Table | Key columns |
|---|---|
| `workflows` | `id`, `name`, `status` (draft/published), `draft_definition`, `published_definition`, `version`, `has_unpublished_changes` |
| `runs` | `id`, `workflow_id`, `workflow_version`, `definition_snapshot` (copy of the published version), `status`, `trigger_type`, `input`, `current_node_id`, `steps_executed`, `ai_tokens_used`, `error`, `cancel_requested`, `available_at`, `lease_owner`, `lease_expires_at` |
| `steps` | `run_id`, `sequence` (unique per run), `node_id`, `node_type`, `status`, `attempt`, `idempotency_key`, `resolved_input`, `output`, `error`, `resume_at`, `tokens_prompt`, `tokens_completion`, `ai_attempts`, `duration_ms` |
| `approvals` | `id`, `run_id`, `node_id`, `step_sequence` (unique per run), `status`, `message`, `decided_by`, `decided_at` |
| `worker_heartbeats` | `worker_id`, `last_seen` |

A run copies the published definition when it is created, so publishing a new version
never changes a run that is already in flight (checked by `reviewer_checks.py`).

## Engine loop

```text
claim run (FOR UPDATE SKIP LOCKED, lease 120 s)
loop:
  if run cancelled → stop
  step = latest step row
  if step is running  → re-execute it with the SAME row and key (crash resume)
  if step is waiting  → delay not due: release; approval undecided: park
  else                → next node; check max_steps; check approval gate for
                        requires_approval nodes; INSERT step (running, key) ; COMMIT
  result = handler(step)               # side effect with Idempotency-Key
  Success      → save output, COMMIT; set current_node, COMMIT
  DelaySignal  → step waiting, resume_at; release run until due
  ApprovalSignal → step waiting + approval row; run waiting_approval
  StepError retryable and attempts < 5 → release with available_at = backoff
  StepError    → step failed, run failed with the error
```

Retries go through the queue (`available_at`), so the worker is free between attempts
and a restart during a backoff loses nothing. Backoff is `min(30, 2 × 2^(attempt-1))`
seconds plus up to 20 % jitter. 4xx responses fail at once; 5xx, 429, timeouts and
connection errors are retried.

The lease is renewed before every model call, and a heartbeat is written every poll.
On start a worker clears leases that have expired.

## Templates

`{{trigger.body.x}}` and `{{nodes.<id>.output.y}}` are resolved by `RunContext` from the
stored trigger body and step outputs. A missing path fails the step with
`template_unresolved` instead of sending an empty value.

## Key decisions

| Decision | Why |
|---|---|
| Postgres as the queue | One moving part; transactional enqueue; `SKIP LOCKED` is the standard pattern |
| Key `{run_id}:{node_id}:{sequence}` | Loops would turn a second real call into a replay with `{run_id}:{node_id}` |
| Separate draft and published definitions; runs copy the definition | Editing never affects a paused run |
| Approval gate checked by the engine, not only the validator | A definition or a model cannot route around it |
| Lock order run → approval everywhere | Concurrent approve and cancel cannot deadlock |
| One OpenAI-compatible AI adapter | Gemini, Groq and Ollama all speak it; the model is configuration |
| Fake AI adapter as default | Tests, CI and key-less demos are deterministic and private |
| `timeout_seconds` not enforced | It would fail runs that are correctly waiting for a human |
| Console at `/console` | The smoke test owns the root routes |

## Problems and fixes

| # | Problem | Fix |
|---|---|---|
| P1 | Seed workflows call `http://localhost:9210`, which is not the mock world inside Docker | `URL_REWRITES` in the HTTP adapter; seed files unchanged |
| P3 | Definitions contain webhook secrets | `trigger.secret` masked as `***` in every response; traces also mask the secret and AI key values |
| P4 | Editing a workflow while a run is paused | Draft and published definitions; runs keep their copy |
| P5 | FastAPI's default `{"detail": …}` errors | Global handlers return the contract shape, including 422 |
| P6 | Mock world down for a few seconds | Queue-scheduled retries with backoff, 5 attempts |
| P7 | `sleep()` in a delay loses the wait on crash | `resume_at` stored; run released until due |
| P8 | Crash after a side effect, before saving | Step and key committed before the call; resume re-sends the same key |
| P9 | `{run_id}:{node_id}` in loops | Sequence added to the key |
| P10 | Mock world stores keys only after it responds | In-flight drill waits for the killed request to finish before resuming |
| P11 | Provided `mock_provider.py` returns text, not JSON | Own `fake` adapter with scripted JSON replies |
| P13 | Windows host: CRLF, no `kill -9` | `.gitattributes` forces LF; drill uses `docker compose kill -s SIGKILL` |
| P15 | Tests racing the live worker | `relay_test` database, own mock world per test session, executor called in-process |
| P16 | `duplication_check.py` flags identical payloads in separate runs | Unique payloads per drill; double webhook checked per key |
| P17 | `up --wait` fails on the one-shot `init` | Start command names `api worker mockworld` |
| P18 | Approve and cancel at the same time | Run row locked before approval row |
| — | Full Gemini Flash models overloaded (503) on 8 Dec | Retried by the engine; live check run on Flash-Lite |

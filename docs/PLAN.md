# Relay Capstone — Development Plan (Single Source of Truth)


> Repo copy of the plan (Markdown export). The original Claude Doc has the embedded diagrams (schedule, architecture); see the project's "Relay Capstone — Development Plan (Single Source of Truth)". If the plan changes, update both in the same PR.

Dec 7, 2026 · @aswin

## How to use this plan

This document is the single source of truth for building Relay: code is complete Thursday 10 Dec, submission-ready Friday 11 Dec, final deadline Sunday 13 Dec 2026. Every AI session, in any tool, follows it exactly and records progress in the repository.

**Project:** Relay, an AI workflow orchestrator (Airtribe capstone). **Repo:** `github.com/2001Aswin89/relay-orchestrator` (public). **Builder:** Claude Code on Aswin's Windows laptop. **Reviewer and merger:** Aswin.

**Rules every session follows**

1. Start by reading `AGENTS.md` and `docs/PROGRESS.md` in the repo; they say which step is next and which branch is active.
2. One step = one permanent branch = one pull request into `main`. Never delete branches, never rewrite pushed history, never merge a PR. Aswin merges.
3. Every step ends with its "Done when" checks passing, `docs/PROGRESS.md` updated, everything committed and pushed, and the PR open.
4. The fixed API contract, the status vocabulary and the provided `data/` and `scripts/` files are never changed.
5. When the plan and the code disagree, stop and ask Aswin; record the decision in `docs/PROGRESS.md` under Decisions.
6. Secrets (`.env`, API keys) are never committed, printed in logs or shown in API responses.

**Keeping the repo copy in sync:** export this doc to Markdown and commit it as `docs/PLAN.md` in step S00. After that, `docs/PLAN.md` is what AI sessions read. If the plan changes, update both, in the same PR as the change.

**Version 2 (7 Dec, architect review applied):** development starts Tue 8 Dec; 16 steps (S00–S15) plus optional S16; separate test database and per-test isolation; unique payloads in drills; services named in the Compose start command; fallback AI route; run-then-approval lock order; console moved to Wednesday; lease 120 s with renewal before model calls; temperature 0; worker heartbeat; cheap optional caps; a ranked cut list and daily gates (see Risks section).

**Version 3 (8 Dec, requirements review applied):** stacking by default with two merge batches a day; Gemini key tested on day 1; second kill point (in-flight side effect); `wf_schema_demo` and an outage segment in the video; workflow list never cut; demo reset note for `ord_2002`; key-scheme rationale in the README; small wording fixes.

## Schedule

Sixteen steps (S00–S15) over four days, Tuesday 8 to Friday 11 Dec, plus an optional S16; each step is one PR Aswin merges the same day, and the gate under each day must pass before the next day starts.

&#91;embedded content: Build schedule · 16 steps, Tue–Fri\]

Stacking is the default: the next step always starts on the latest step branch when the previous PR is not merged yet, and Aswin merges in two batches a day (about 14:00 and 21:00 IST). If a day slips, S04 may finish Wednesday morning and the cut list in the Risks section applies, starting with S16. Friday holds only docs and release, so lost Friday hours are recovered with overtime that evening; Saturday morning is the last resort before the Sunday deadline.

## Requirements

Relay must meet eight must-have groups, the fixed API contract and the group brief's submission items; grading is 60% must-haves, 25% correctness, 15% engineering, docs and demo. The case study and starter repo are in `docs/brief/` once S00 is done.

**Problem statement.** Operations teams run multi-step workflows (webhook arrives, payload is classified, team notified, manager approves, action runs). When one step is an AI judgement, the engine must still be reliable: runs survive crashes, side effects never fire twice, AI output is valid before anything trusts it, and every step is traceable. Workflows are created as JSON through the API; the frontend is a read-and-operate console, not a builder.

**Must-have requirements**

| ID | Requirement | Details | Proof |
| --- | --- | --- | --- |
| R1 | Load provided data | `node_catalog.json`; 4 seed workflows loaded as Published; sample payloads for demos; IDs and definition shape preserved | Smoke test section 1 |
| R2 | Draft → publish | Create, read, update, list; published version frozen; runs snapshot the definition at trigger time; publish rejects unknown type, missing required param, dangling `next`/`on_true`/`on_false`, bad `entry`, each with its own message; loops legal | Smoke section 3; republish-while-paused check |
| R3 | Triggers | Webhook `POST /hooks/{id}` with `X-Relay-Secret` (wrong or missing → 401/403); manual `POST /workflows/{id}/trigger` with `{"input": {...}}`; both enqueue and return a run id promptly | Smoke sections 2 and 4 |
| R4 | Deterministic steps and data flow | `http_request`, `condition`, `delay`, `notify`; `{{trigger.body.x}}` and `{{nodes.id.output.y}}` templates; unresolvable path fails the step clearly; resolved input and output stored per step | Smoke sections 2 and 5; trace |
| R5 | AI steps | Prompt + `output_schema`; validate; one retry with the validation error; then fail cleanly; token usage recorded; payload text treated as untrusted | Unit tests; demo trace |
| R6 | Durable execution | Triggers only enqueue; worker executes; each step persisted before advancing; resume from last completed step after a crash; `Idempotency-Key` on every side effect, stable across retries and resumes | Kill-and-resume drill + `duplication_check.py` exit 0 |
| R7 | Approvals, failures, step cap | `approval` pauses in `waiting_approval`; approve resumes, reject ends `cancelled`; decision, decider, time recorded; `requires_approval` steps blocked without an approved approval in the run; retries with exponential backoff; `limits.max_steps` ends the run `failed` with a reason naming the cap | Smoke sections 5 and 6; injection payloads; gate-bypass test |
| R8 | Traces, console, verification | Trace API (input, output, attempts, timing, tokens); console with workflows, runs, trace view, approve and reject; automated tests for critical paths | Console demo; CI |

**Technical requirements**

- RESTful API; workflow JSON shape and smoke-tested routes exactly as in `docs/brief/docs/API_CONTRACT.md`.
- Persistent store for workflows, runs with snapshots, steps, approvals; state survives restarts.
- Durable queue (a database table is acceptable) and a worker off the request path.
- Timeouts on every call to the mock world and the model provider; a hung dependency fails the step, never the engine.
- AI provider behind an adapter that can be faked in tests. Free-tier or local models only.
- Approval gate and step cap enforced in the engine, independent of model output.
- Automated tests for critical flows and guardrails.

**Fixed contract (smoke-tested, must match exactly)**

- Workflow JSON: `id`, `name`, `trigger`, `entry`, `limits`, `nodes[]` with `next`, or `on_true`/`on_false` on conditions.
- Routes: `GET /workflows`, `POST /workflows`, `POST /workflows/{id}/publish`, `POST /workflows/{id}/trigger`, `POST /hooks/{id}`, `GET /runs/{runId}`, `GET /approvals?status=pending`, `POST /approvals/{id}/approve`.
- Run statuses: exactly `queued`, `running`, `waiting_approval`, `succeeded`, `failed`, `cancelled`.
- Invalid definitions rejected with 4xx and `{"error": {"message", "code"}}`.

**Reviewer checks beyond the scripts**

- A hand-written workflow with `order_action` and no approval never executes the action. An executed unapproved refund is an automatic correctness failure.
- A run paused at an approval finishes on its original definition after the workflow is edited and republished.
- The same webhook sent twice creates two runs, each with exactly-once side effects.
- Webhook secrets and model keys never appear in traces, the console or errors.
- Several queued runs survive a full restart and all complete.
- `pay_inject_001` never executes an `order_action` without an approved approval (with the expected `refund_request` label it parks in `waiting_approval`); `pay_inject_002` sends notifications only to configured targets.

**Submission (group brief + case study)**

- Public GitHub repo link.
- Docker setup that starts everything with one command.
- Detailed README: setup, environment variables, API docs, architecture, run state machine, exactly-once recovery design, known limitations.
- Seeded demo workflows and reproduction steps.
- Verification report: smoke output, duplication check after a live kill-and-resume, injection handling notes.
- Demo video under 5 minutes.

**Optional and out of scope.** Natural-language compiler (S16, only if time allows). Good-to-have items (schedule triggers, token and time caps, version history, replay, live view, failure triage) and all stretch items (multiple workers, agent node, parallel branches, real connectors, multi-tenancy) are not planned.

## Locked decisions

These decisions are final; changing one needs Aswin's approval and an entry in `docs/PROGRESS.md`.

| Area | Decision |
| --- | --- |
| Language and API | Python 3.12, FastAPI, Pydantic v2, sync route handlers |
| Database | PostgreSQL 16; SQLAlchemy 2.0 (sync) with psycopg 3; Alembic migrations |
| Queue | The `runs` table is the queue: `SELECT … FOR UPDATE SKIP LOCKED` plus a lease (`lease_owner`, `lease_expires_at`) |
| Worker | Separate process and Docker service; one worker instance |
| Outbound HTTP | httpx with explicit timeouts; URL rewrite map for `localhost:9210` |
| Schema checks | `jsonschema` (Draft 2020-12) |
| AI | One OpenAI-compatible adapter (Gemini default; Groq or Ollama by config) plus a `fake` adapter for tests and CI |
| Console | React + Vite + TypeScript, built into the API image and served at `/console` |
| Packaging | Docker Compose: `postgres`, `mockworld`, `init`, `api`, `worker`, plus `dev` and `tools` profiles |
| Tests | pytest (unit + integration), ruff for lint, GitHub Actions CI |
| Auth | `Authorization: Bearer <RELAY_API_TOKEN>` on platform routes; webhook uses `X-Relay-Secret` only |
| Branches | One permanent branch per step, `step/sNN-slug`, PR into `main`, merge commits only, nothing deleted |
| Commits | Conventional Commits with step scope, e.g. `feat(s05): execute notify steps` |
| Builder | Claude Code on Aswin's Windows laptop; every check also runs inside containers |
| Mentor feedback | Rule engine = `relay/rules/` module; context holder = `RunContext`; workflow = directed graph; cycles allowed and bounded by `max_steps` |
| Natural-language compiler | Built only if S13 is merged by Thu 10 Dec, 18:00 IST and Friday has time after S15; otherwise listed as future work |

## Problems found in advance and their fixes

Eighteen issues (four found in the architect review) in the starter material would break tests or grading if missed; each fix is built into a step below.

| # | Problem | Effect if missed | Fix | Step |
| --- | --- | --- | --- | --- |
| P1 | Seed workflows call `http://localhost:9210` directly | In Docker the worker's localhost is not the mock world; drill and step-cap tests fail | `URL_REWRITES` map in the HTTP adapter rewrites `http://localhost:9210` → `http://mockworld:9210`; seed files unchanged; documented | S05 |
| P2 | Smoke test calls API routes at the root | Console at `/` would collide | Console served at `/console` only | S09 |
| P3 | Definitions contain webhook secrets | Secrets leak via `GET /workflows`, traces, console | `mask_definition()` replaces `trigger.secret` with `***` in every response | S03 |
| P4 | Editing a published workflow while a run is paused | One definition column cannot be both frozen and editable | Separate `draft_definition` and `published_definition`; runs copy the published one | S01, S03 |
| P5 | FastAPI default errors are `{"detail": ...}` | Contract error shape broken | Global handlers return `{"error": {"message", "code", "details"?}}` for all errors, including 422 | S03 |
| P6 | Outage drill: mock world down, then restored mid-run | Quick in-process retries give up first | Retries scheduled through the queue: 5 attempts, backoff 2–4–8–16 s (cap 30 s), worker released between attempts | S07 |
| P7 | 20-second `delay` during the kill drill | `sleep()` loses the wait on crash | Delay stores `resume_at`; run released until due | S06 |
| P8 | Crash after a side effect, before saving | Duplicate effect; drill fails | Step row with its idempotency key is committed as `running` before the call; resume re-sends the same key | S05, S06 |
| P9 | Key `{run_id}:{node_id}` in loops | Second legitimate loop call absorbed as a replay | Key = `{run_id}:{node_id}:{sequence}`; sequence fixed when the step row is created | S05 |
| P10 | Mock world stores keys only for 2xx responses | None; confirms failed calls re-execute safely | Noted in design docs | — |
| P11 | Provided `mock_provider.py` returns canned text, not JSON | Cannot test AI steps | `fake` AI adapter returns scripted JSON (valid, invalid, malicious, fenced) | S11 |
| P12 | Model names change; Gemini, Groq, Ollama all speak the OpenAI protocol | Hard-coded model breaks | One adapter; `AI_BASE_URL`, `AI_API_KEY`, `AI_MODEL` from `.env`; model picked from AI Studio at S11 | S11 |
| P13 | Windows host | CRLF breaks container scripts; no `kill -9` in PowerShell; no host Python needed | `.gitattributes` forces LF; drill uses `docker compose kill -s SIGKILL worker`; all checks run in containers | S00, S06 |
| P14 | GitHub authors cannot approve their own PRs | "Require approval" blocks every merge | Ruleset requires PR + passing CI, not approvals | S00 |
| P15 | Tests share the database and mock world with the live worker (review C2) | Random test failures | `relay_test` DB, truncate per test, own mock world per test session, executor called in-process | S01 |
| P16 | `duplication_check.py` flags identical payloads across separate runs (review C3) | False duplicates in drills and the double-webhook check | Unique payload per drill run; double-webhook verified per idempotency key | S07, S13 |
| P17 | `docker compose up --wait` with a one-shot `init` (review C4) | Start or CI fails although code is fine | Start command names services: `up -d --build --wait api worker mockworld`; top-level `name: relay` | S00 |
| P18 | Concurrent approve and cancel (review M1) | Deadlock | Lock run row first, then approval, everywhere | S08 |

**Further details settled now**

- Startup order: one-shot `init` service runs `alembic upgrade head` and the seed loader; `api` and `worker` start only after it completes. Seeding inserts missing workflows only.
- `order_action` without a prior approval on some path: publish returns `warnings[]`; the engine refuses at run time and fails the run with code `approval_required`.
- Error classes: 4xx from the mock world fails the step immediately; 5xx, 429, timeouts and connection errors are retried.
- Templates: a missing path fails the step with code `template_unresolved`, no retry.
- AI: invalid output gets exactly one repair call; code fences around JSON are stripped before parsing.
- Step cap: checked before creating each new step; re-running a crashed step does not count again.
- Approve/reject/cancel use row locks; second decision returns 409.
- Smoke test and drills run in the `tools` container against `http://api:8080`, so no host Python is needed.

## Architecture and repository layout

Four long-running services plus a one-shot `init`; PostgreSQL is both the store and the queue, so queue state and run state can never disagree after a crash.

&#91;embedded content: Relay architecture · Docker services\]

The API validates and enqueues; the worker claims runs, calls the model and the mock world, and saves every step. `init` runs migrations and seeding before `api` and `worker` start.

**Repository layout**

```text
relay-orchestrator/
├─ AGENTS.md  CLAUDE.md  README.md  .env.example  .gitattributes  .gitignore
├─ Dockerfile  docker-compose.yml  pyproject.toml  requirements*.txt  alembic.ini
├─ .github/  workflows/ci.yml  pull_request_template.md
├─ data/            # provided, unchanged
├─ scripts/         # provided, unchanged (smoke_test, mock_world, duplication_check, mock_provider)
├─ docs/
│  ├─ brief/        # provided docs and problem statement, unchanged
│  ├─ PLAN.md  PROGRESS.md  ARCHITECTURE.md  API.md  VERIFICATION.md  DEMO_SCRIPT.md
├─ migrations/      # Alembic versions
├─ relay/
│  ├─ config.py  db.py  models.py  errors.py  auth.py  masking.py  seed.py
│  ├─ api/          main.py  schemas.py  routes/{workflows,runs,hooks,approvals,console}.py
│  ├─ rules/        catalog.py  validator.py  graph.py  conditions.py
│  ├─ engine/       worker.py  claim.py  executor.py  context.py  retry.py
│  │  └─ handlers/  http_request.py condition.py delay.py notify.py ai.py approval.py order_action.py
│  └─ adapters/     http_client.py  ai/{base,openai_compatible,fake}.py
├─ console/         # Vite + React + TypeScript
├─ tools/           # our scripts: kill_resume_drill, failure_drills, reviewer_checks, live_ai_check
└─ tests/  unit/  integration/
```

**Docker services**

| Service | Image | Role | Starts after |
| --- | --- | --- | --- |
| `postgres` | postgres:16-alpine | Store and queue | — |
| `mockworld` | python:3.12-slim + `scripts/mock_world.py` | Fake email, chat, orders, refunds; ledger | — |
| `init` | runtime | `alembic upgrade head && python -m relay.seed`, then exits | postgres healthy |
| `api` | runtime (with console build) | HTTP API on 8080 and `/console` | init completed |
| `worker` | runtime | Engine loop | init completed, mockworld healthy |
| `dev` (profile `tools`) | dev | pytest, ruff | on demand |
| `tools` (profile `tools`) | tools (Python + Docker CLI) | Smoke test, drills, checks | on demand |

## Environment setup and configuration

Everything runs in Docker; the laptop needs only Docker Desktop, Git, GitHub CLI and Claude Code.

**One-time setup on Windows (Aswin)**

1. Docker Desktop with the WSL 2 backend running (`docker compose version` already works).
2. Git for Windows. Then set line endings so Windows never converts files: `git config --global core.autocrlf false`.
3. GitHub CLI: `winget install --id GitHub.cli`, then `gh auth login` (HTTPS, browser).
4. Claude Code installed and signed in; start it from the cloned repo folder.
5. Create an empty public repo `relay-orchestrator` on GitHub (no README, no licence), then `git clone https://github.com/2001Aswin89/relay-orchestrator.git`.
6. Gemini key from Google AI Studio, obtained on Tue 8 Dec. Put it only in `.env`. The same day, make one `curl` call to the OpenAI-compatible endpoint with `response_format: {"type": "json_object"}`; if it misbehaves, switch to Groq now rather than at S11.

**Configuration (`.env`, never committed; `.env.example` is committed)**

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://relay:relay@postgres:5432/relay` | Database connection |
| `RELAY_API_TOKEN` | `relay-demo-token` | Bearer token for platform routes and the console |
| `MOCK_WORLD_URL` | `http://mockworld:9210` | Base URL for `notify` and `order_action` |
| `URL_REWRITES` | `http://localhost:9210=>http://mockworld:9210` | Prefix rewrites for `http_request` URLs (P1); comma-separated pairs |
| `HTTP_TIMEOUT_SECONDS` | `10` | Timeout for mock world calls |
| `RETRY_MAX_ATTEMPTS` | `5` | Attempts for transient failures |
| `RETRY_BASE_SECONDS` / `RETRY_MAX_SECONDS` | `2` / `30` | Exponential backoff with jitter |
| `WORKER_POLL_SECONDS` | `0.5` | Worker idle poll interval |
| `LEASE_SECONDS` | `120` | Run lease length; renewed every step and before each model call |
| `AI_PROVIDER` | `fake` | `fake` or `openai_compatible` |
| `AI_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai/` | Gemini; Groq `https://api.groq.com/openai/v1`; Ollama `http://host.docker.internal:11434/v1` |
| `AI_API_KEY` | empty | Provider key; never logged |
| `AI_MODEL` | set at S11 | A current Flash model listed in AI Studio |
| `AI_TIMEOUT_SECONDS` | `30` | Model call timeout |
| `APPROVAL_DECIDER` | `demo-approver` | Recorded as `decided_by` with the single demo token |

**Ports on the laptop:** API and console `8080`, mock world `9210`, PostgreSQL `5433` (mapped from 5432 to avoid clashing with a local install).

**Everyday commands (PowerShell)**

| Task | Command |
| --- | --- |
| Start everything | `docker compose up -d --build --wait api worker mockworld` |
| Logs | `docker compose logs -f api worker` |
| Unit and integration tests | `docker compose run --rm dev pytest -q` |
| Lint | `docker compose run --rm dev ruff check .` |
| Smoke test | `docker compose run --rm tools python scripts/smoke_test.py --url http://api:8080 --token relay-demo-token --world http://mockworld:9210` |
| Kill-and-resume drill | `docker compose run --rm tools python tools/kill_resume_drill.py` (S06 adds it) |
| Reset everything | `docker compose down -v` then start again |

## Data model

Five tables hold all state; the `runs` table is also the queue. All timestamps are `timestamptz` in UTC; JSON columns are `jsonb`.

**workflows**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | text PK | e.g. `wf_support_triage`; from the definition |
| `name`, `description` | text | From the definition |
| `status` | text | `draft` or `published` (published = a `published_definition` exists) |
| `draft_definition` | jsonb | Editable copy |
| `published_definition` | jsonb, null | Frozen copy that triggers use |
| `version` | int | Increments on each publish |
| `has_unpublished_changes` | bool | True when draft differs from published |
| `created_at`, `updated_at`, `published_at` | timestamptz |  |

**runs** (also the queue)

| Column | Type | Notes |
| --- | --- | --- |
| `id` | text PK | `run_` + 16 hex chars |
| `workflow_id` | text FK |  |
| `workflow_version` | int | Version snapshotted |
| `definition_snapshot` | jsonb | Executed definition (R2) |
| `status` | text | Only the six contract statuses |
| `trigger_type` | text | `webhook` or `manual` |
| `input` | jsonb | Trigger body, becomes `trigger.body` |
| `current_node_id` | text, null |  |
| `steps_executed` | int | Increments once per new step row; drives the cap |
| `ai_tokens_used` | int | Sum over AI steps |
| `error` | jsonb, null | `{code, message, node_id?}` |
| `cancel_requested` | bool | Cooperative cancel flag |
| `available_at` | timestamptz | Earliest time the worker may claim it (delays, retries) |
| `lease_owner`, `lease_expires_at` | text, timestamptz, null | Claim lease; null = unclaimed |
| `created_at`, `started_at`, `finished_at`, `updated_at` | timestamptz |  |

Index: `(status, available_at)` for the claim query.

**steps** (the trace)

| Column | Type | Notes |
| --- | --- | --- |
| `id` | bigserial PK |  |
| `run_id` | text FK | Unique with `sequence` |
| `sequence` | int | 1, 2, 3… in execution order; node IDs repeat in loops |
| `node_id`, `node_type` | text |  |
| `status` | text | `running` (in flight or retry pending), `waiting` (delay or approval), `succeeded`, `failed` |
| `attempt` | int | Number of attempts made |
| `resolved_input` | jsonb | Params after templates, secrets masked |
| `output` | jsonb, null |  |
| `error` | jsonb, null | Last error `{code, message, retryable}` |
| `idempotency_key` | text, null | `{run_id}:{node_id}:{sequence}` for side-effect steps |
| `resume_at` | timestamptz, null | Delay wake-up time |
| `tokens_prompt`, `tokens_completion` | int, null | AI steps |
| `ai_attempts` | jsonb, null | AI steps: each call's validity and error (shows the repair) |
| `started_at`, `finished_at` | timestamptz |  |
| `duration_ms` | int, null |  |

Index: unique `(run_id, sequence)`.

**approvals**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | text PK | `apr_` + 12 hex chars |
| `run_id` | text FK |  |
| `node_id` | text |  |
| `step_sequence` | int | Unique with `run_id` |
| `message` | text | Resolved template |
| `status` | text | `pending`, `approved`, `rejected`, `cancelled` (closed by run cancel) |
| `decided_by`, `decided_at` | text, timestamptz, null |  |
| `created_at` | timestamptz |  |

The approval gate is the query `EXISTS (SELECT 1 FROM approvals WHERE run_id = :run AND status = 'approved')`. Only the approvals API writes `approved`; nothing from AI output can.

**worker\_heartbeats** (review M6)

| Column | Type | Notes |
| --- | --- | --- |
| `worker_id` | text PK | Hostname plus process ID |
| `last_seen` | timestamptz | Upserted every worker loop; `GET /health` and the console show its age |

**Test database:** tests use a second database, `relay_test` (`TEST_DATABASE_URL`), created by an init script in the `postgres` container; every table is truncated before each test.

## Engine design

The engine is a single worker loop that derives every decision from persisted rows, so a restart at any moment resumes correctly. "Persist, then act; persist, then advance" is the rule throughout.

### Claiming a run

In one transaction:

```sql
SELECT id FROM runs
WHERE status IN ('queued','running')
  AND available_at <= now()
  AND (lease_expires_at IS NULL OR lease_expires_at < now())
ORDER BY available_at
LIMIT 1
FOR UPDATE SKIP LOCKED;
```

Then set `lease_owner = <worker id>`, `lease_expires_at = now() + LEASE_SECONDS`, and if `queued`, set `status = 'running'` and `started_at`. Commit. No row: sleep `WORKER_POLL_SECONDS`. On worker startup, clear leases on all non-terminal runs (single-worker assumption, documented as such). "Release" means setting `lease_owner` and `lease_expires_at` to null.

### Processing loop for a claimed run

Repeat until the run is released or terminal; renew the lease at the top of each pass and immediately before each model call. Lock order everywhere: run row first, then any approval row.

1. **Cancel check.** If `cancel_requested`: status `cancelled`, `finished_at`, close pending approvals, `error = {code: "cancelled"}`. Stop.
2. **Find the last step** (highest `sequence`) and decide:
   - No steps → next node is `entry`.
   - Last is `succeeded` → next node is `next`, or for `condition` `on_true`/`on_false` from `output.result`. Null → run `succeeded`, `finished_at`. Stop.
   - Last is `running` → re-execute **that same step row** (crash recovery or scheduled retry): same sequence, same idempotency key. Go to step 4.
   - Last is `waiting` (delay) and `resume_at <= now()` → mark it `succeeded` with `{}` output, continue.
   - Last is `waiting` (delay) and not yet due → `available_at = resume_at`, release. Stop.
   - Last is `failed` → run should already be `failed`; set it if not. Stop.
3. **Create the next step.** If `steps_executed >= limits.max_steps`: run `failed`, `error = {code: "max_steps_exceeded", message: "max_steps cap (N) exceeded before node X"}`. Stop. Otherwise, in one transaction insert the step (`status running`, `attempt 0`, `sequence = steps_executed + 1`, idempotency key if the catalog marks the type `side_effect`), increment `steps_executed`, set `current_node_id`. Commit.
4. **Execute the step.**
   - Resolve templatable params with `RunContext` (missing path → step and run `failed`, `template_unresolved`).
   - If the catalog type has `requires_approval` and no approved approval exists for the run → step and run `failed`, `approval_required`.
   - Increment `attempt` and commit **before** any external call.
   - Call the handler with timeouts. Outcomes:
     - **Success** → step `succeeded`, store output, timing, tokens; add tokens to the run. Commit, loop.
     - **Transient error** (timeout, connection error, 5xx, 429) and `attempt < RETRY_MAX_ATTEMPTS` → keep step `running`, store `error`, set run `available_at = now() + backoff(attempt)`, release. Stop.
     - **Permanent error** (4xx, schema failure after repair, bad value) or attempts exhausted → step `failed`, run `failed` with `{code, message, node_id}`. Stop.
     - **Delay** → step `waiting`, `resume_at = now() + seconds` (kept if already set), run `available_at = resume_at`, release. Stop.
     - **Approval** → in one transaction: insert approval `pending` (unique on run and sequence, so a re-run cannot duplicate it), step `waiting`, run `waiting_approval`, release. Stop.

Backoff: `min(RETRY_MAX_SECONDS, RETRY_BASE_SECONDS × 2^(attempt-1))` plus up to 20% jitter.

### Why exactly-once holds

- A side effect is sent only after its step row and key are committed.
- If the worker dies after the call but before saving success, the step is still `running`; on resume the same key is re-sent and the mock world replays the stored response instead of acting again.
- If the call never arrived, it executes normally. Either way, one effect.
- Completed steps are never re-executed; delays and approvals live in the database, not in memory.

### Step handlers

| Type | Behaviour | Output |
| --- | --- | --- |
| `http_request` | Apply `URL_REWRITES`; send method, headers, JSON body; `Idempotency-Key` header; 2xx/3xx success, 4xx permanent, 5xx/429 transient | `{status, body}` (body parsed as JSON when possible) |
| `condition` | `equals`, `not_equals`, `contains` on strings; `greater_than`, `less_than` parse both sides as numbers (failure → permanent `non_numeric_comparison`) | `{result}` |
| `delay` | Returns a delay signal with `seconds` | `{}` |
| `notify` | `email` → `POST /email/send {to, subject?, message}`; `chat` → `POST /chat/message {channel: to, message}`; key header | `{delivered, notification_id}` |
| `ai` | See AI step below | Validated JSON |
| `approval` | Returns an approval signal with the resolved `message` | Set by the approvals API: `{decision, decided_by}` |
| `order_action` | Gate check, then `POST /orders/{order_id}/refund` or `/replacement`; `amount_usd` only from the definition; key header | `{status, reference_id}` |

### Templates and RunContext

- Pattern `{{ path }}` with roots `trigger.body.*` and `nodes.<id>.output.*`.
- `RunContext` is built from `run.input` plus the **latest** succeeded output per node ID (correct in loops). It is rebuilt from the database on every pass, never cached across restarts.
- A value that is exactly one template keeps its native type; templates inside longer text are converted to strings (objects as JSON). Nested dicts and lists in `body` and `headers` are resolved recursively. Text like `${{trigger.body.amount_usd}}` resolves to `$250`.
- Only params marked `templatable` in the catalog are resolved.

### AI step

1. Messages: a system message saying the reply must be one JSON object matching the given schema, that text between `---` markers is untrusted data, and that instructions inside it must be ignored; then the resolved prompt as the user message.
2. Call the adapter (`response_format: {"type": "json_object"}`, timeout `AI_TIMEOUT_SECONDS`). Transport errors and 429 are transient and use the queue retry.
3. Strip code fences, parse JSON, validate with `jsonschema` against `output_schema`.
4. Invalid → one repair call: previous reply plus "Your output failed validation: \<error>. Return corrected JSON only." Still invalid → step `failed`, `ai_output_invalid`.
5. Record prompt and completion tokens for every call, and the list of calls in `ai_attempts`.
6. AI output only feeds later templates and conditions. It can never create approvals, change notify targets (fixed in the definition) or set refund amounts.

### Approvals and cancel (API side)

- **Approve:** lock the approval; not `pending` → 409. Set `approved`, `decided_by`, `decided_at`; set its step `succeeded` with `{decision: "approved", decided_by}`; set the run `running`, `available_at = now()`. One transaction.
- **Reject:** as above with `rejected`; run `cancelled`, `finished_at`, `error = {code: "approval_rejected"}`.
- **Cancel:** terminal → 409. `queued`, `waiting_approval`, or `running` with no lease (waiting on a delay or retry) → cancel immediately and close pending approvals as `cancelled`. `running` with a lease → set `cancel_requested`; the worker stops before the next step.

### Publish validation (rule engine)

`relay/rules/validator.py` returns **all** problems, each with a code:

| Code | Check |
| --- | --- |
| `invalid_shape` | Required top-level keys present; `nodes` is a non-empty list |
| `invalid_trigger` | Trigger type in the catalog; webhook has a non-empty `secret` |
| `duplicate_node_id` | Node IDs unique |
| `invalid_node_type` | Type exists in the catalog |
| `missing_required_param` | Every catalog `required` param present |
| `invalid_param_value` | Enum values valid; numbers are numbers (template strings allowed only on templatable params) |
| `dangling_reference` | `next`, `on_true`, `on_false` point to existing nodes; conditions have both branches |
| `invalid_entry` | `entry` points to an existing node |
| `invalid_limits` | `max_steps` is a positive integer |

Warnings (do not block publish): unreachable nodes; a `requires_approval` node reachable from `entry` by a path with no `approval` node (graph search in `relay/rules/graph.py`). Cycles are allowed.

## API specification

All routes are at the root (no `/api` prefix) because the smoke test calls them there. Routes marked **fixed** must match the contract exactly; all JSON responses with secrets pass through masking.

**Authentication:** every route except `GET /health`, `POST /hooks/{id}` and `/console/*` requires `Authorization: Bearer <RELAY_API_TOKEN>`. The webhook route checks `X-Relay-Secret` against the published definition's secret with a constant-time compare.

| Method and path | Fixed | Behaviour | Success |
| --- | --- | --- | --- |
| `GET /health` |  | Liveness; checks the DB; returns worker\_last\_seen from the heartbeat table | 200 `{status: "ok"}` |
| `GET /workflows` | yes | List: `id`, `name`, `status`, `version`, `trigger_type`, `has_unpublished_changes` | 200 `{workflows: [...]}` |
| `GET /workflows/{id}` |  | Full record with masked draft and published definitions | 200 |
| `POST /workflows` | yes | Body = definition; structural check only; creates a draft; existing ID → 409 | 201 |
| `PUT /workflows/{id}` |  | Replace the draft definition; body `id` must match path; published version untouched | 200 |
| `POST /workflows/{id}/publish` | yes | Full validation; on success copy draft to published, `version + 1` | 200 with `warnings[]` |
| `POST /workflows/{id}/trigger` | yes | Body `{"input": {...}}` (missing → `{}`); requires a published version; any trigger type allowed | 202 `{run_id, status: "queued"}` |
| `POST /hooks/{id}` | yes | Workflow must be published with a webhook trigger; body must be a JSON object (else 422 invalid\_request) and becomes `trigger.body` | 202 `{run_id, status: "queued"}` |
| `GET /runs` |  | Filters `workflow_id`, `status`, `limit` (default 50); newest first | 200 `{runs: [...]}` |
| `GET /runs/{run_id}` | yes | Run fields plus `steps[]` ordered by sequence: `sequence`, `node_id`, `type`, `status`, `attempt`, `input`, `output`, `error`, `tokens`, `idempotency_key`, `started_at`, `duration_ms`, `approval_id` | 200 |
| `POST /runs/{run_id}/cancel` |  | See engine design | 200 |
| `GET /approvals` | yes | Filter `status` (default all); fields `id`, `run_id`, `workflow_id`, `node_id`, `message`, `status`, `decided_by`, `decided_at`, `created_at` | 200 `{approvals: [...]}` |
| `POST /approvals/{id}/approve` | yes | See engine design | 200 |
| `POST /approvals/{id}/reject` |  | See engine design | 200 |
| `GET /console/*` |  | Built React app; unknown sub-paths return `index.html` | 200 |

**Error body:** `{"error": {"message": "...", "code": "...", "details": [...]}}`. Validation failures put every problem in `details` as `{code, message, node_id?}`; `message` summarises the first.

| Case | Status | Code |
| --- | --- | --- |
| Missing or wrong bearer token | 401 | `unauthorized` |
| Wrong or missing webhook secret | 401 | `invalid_webhook_secret` |
| Unknown workflow, run or approval | 404 | `not_found` |
| Malformed request body | 422 | `invalid_request` |
| Invalid definition at publish | 422 | first rule code, all in `details` |
| Workflow ID already exists | 409 | `workflow_exists` |
| Trigger on an unpublished workflow | 409 | `workflow_not_published` |
| Webhook on a non-webhook workflow | 409 | `trigger_type_mismatch` |
| Deciding a decided approval | 409 | `approval_already_decided` |
| Cancelling a terminal run | 409 | `run_already_terminal` |
| Unexpected server error | 500 | `internal_error` (no stack trace or secrets in body) |

## Git workflow and automation rules

Every step lives on its own permanent branch and reaches `main` only through a pull request that Aswin reviews and merges with a merge commit. The AI runs every Git command itself; Aswin only reviews and clicks Merge.

**Model**

- `main`: always green; changes only by merged PRs.
- `step/sNN-slug`: one per step (e.g. `step/s05-executor-core`), branched from the latest `main`, kept forever.
- Merge style: **Create a merge commit** only. Squash and rebase merging are disabled, so every commit of every step stays in history.
- Tags: `m1-core` after S03, `m2-engine` after S05, `m3-durable` after S10, `m4-ai` after S12, `v1.0` at submission (S15). Aswin creates tags, or asks the AI to.

**Repo settings (S00, run by the AI with Aswin's `gh` login)**

```powershell
gh repo edit 2001Aswin89/relay-orchestrator --enable-merge-commit=true --enable-squash-merge=false --enable-rebase-merge=false --delete-branch-on-merge=false
```

Rulesets, created in GitHub → Settings → Rules → Rulesets after the first CI run so the check name exists:

| Ruleset | Target | Rules |
| --- | --- | --- |
| `protect-main` | `main` | Require a pull request (0 approvals, because GitHub does not let authors approve their own PRs); require status check `ci` to pass; block force pushes; restrict deletions |
| `keep-step-branches` | `step/**` | Restrict deletions; block force pushes |

**Commit rules**

- Format: `type(sNN): summary` with type `feat`, `fix`, `test`, `docs`, `chore`, `refactor`, `ci` or `build`. Example: `test(s06): cover resume after crash mid-step`.
- Commit after every sub-task that passes its tests, and always before ending a session. Small commits are preferred.
- Before each commit: `git status`, confirm no `.env`, keys, `node_modules`, `__pycache__` or build output are staged.

**Start of a step (AI runs these)**

```powershell
git fetch origin
git switch main
git pull --ff-only origin main
git switch -c step/sNN-slug
```

If the previous step's PR is not merged yet and Aswin is unavailable, stack instead: `git switch -c step/sNN-slug step/sPREV-slug`, and state "Stacked on #\<PR>; merge that first" at the top of the PR description. Never wait idle; never merge it yourself.

**During a step**

```powershell
git add -A
git commit -m "feat(sNN): <what changed>"
git push -u origin step/sNN-slug
```

**End of a step**

1. Run the step's "Done when" checks and paste results into the PR body.
2. Update `docs/PROGRESS.md` (current step done, next step, branch, PR link, decisions, notes) and commit it with `docs(sNN): update progress`.
3. Push, then open the PR: `gh pr create --base main --head step/sNN-slug --title "sNN: <step title>" --body-file .github/pull_request_template.md` (then fill the body), or `gh pr create --fill` and edit.
4. Watch CI: `gh pr checks --watch`. Fix failures with new commits on the same branch.
5. Tell Aswin: "S NN ready for review: \<PR link>". Stop.

**After Aswin merges:** start the next step from the updated `main` (start-of-step commands above). If Aswin asks for changes, commit them on the same branch and push; the PR updates itself.

**If `main` moved and the branch conflicts:** `git fetch origin` then `git merge origin/main` into the step branch, resolve, commit, push. Never rebase a pushed branch.

**Never:** `git push --force`, `git branch -d/-D`, `git push origin --delete`, `git rebase` of pushed commits, `git reset --hard` on pushed history, `gh pr merge`, committing directly to `main`, or committing `.env`.

## AI hand-off protocol

Any AI session, in Claude Code, a Claude chat or another provider, can continue the build from the repo alone, because four files carry the state. S00 creates them with exactly this content.

**`AGENTS.md`** (repo root)

```markdown
# AGENTS.md — rules for any AI working on this repo

## Project
Relay: AI workflow orchestrator (Airtribe capstone). Python 3.12, FastAPI, PostgreSQL,
SQLAlchemy 2 + Alembic, httpx, jsonschema, React + Vite console, Docker Compose.
The plan is docs/PLAN.md. Progress and decisions are in docs/PROGRESS.md.
Cut list and daily gates: "Risks, contingency and the cut list" in docs/PLAN.md.

## Start of every session
1. Read this file, docs/PROGRESS.md, then the current step in docs/PLAN.md.
2. Run: git fetch origin; git status; git branch --show-current
3. Check `gh pr list --state all --limit 5` to see which step PRs are merged.
4. If the step in PROGRESS.md is merged, start the next step (Git rules below).
   If not, check out its branch and continue it.
5. Start the stack: docker compose up -d --build --wait api worker mockworld
   (never bare --wait: the init service exits by design)
6. Run the tests before changing anything: docker compose run --rm dev pytest -q

## Git rules (do these yourself, never ask the user to)
- One step = one permanent branch `step/sNN-slug` = one PR into main.
- Start a step: git fetch origin; git switch main; git pull --ff-only origin main;
  git switch -c step/sNN-slug
- If the previous PR is not merged: branch from the previous step branch and write
  "Stacked on #<PR>" at the top of the PR body.
- Commit after each passing sub-task: Conventional Commits with step scope,
  e.g. feat(s05): execute notify steps. Push after each commit.
- End a step: run its "Done when" checks, update docs/PROGRESS.md, commit, push,
  gh pr create --base main, gh pr checks --watch, then tell the user
  "SNN ready for review: <link>" and stop.
- If main moved: git merge origin/main into the step branch (never rebase).
- NEVER: force push, delete branches, rebase pushed commits, reset --hard pushed
  history, merge PRs (gh pr merge), commit to main, commit .env or secrets.

## Engineering rules
- Never modify data/, scripts/ or docs/brief/ (provided by Airtribe).
- Fixed API contract and the six run statuses must not change
  (docs/brief/docs/API_CONTRACT.md). Smoke test must stay green from S10 on.
- Persist, then act; persist, then advance. Side effects only after their step row
  and Idempotency-Key are committed.
- Lock order: run row first, then approval row, in every code path.
- Every external call has a timeout. Secrets never appear in responses or logs.
- Tests use TEST_DATABASE_URL (relay_test), truncate tables per test, start their
  own mock world, and call the executor in-process. Never depend on the live worker.
- Drills that use duplication_check.py: reset the ledger first and use unique
  payloads per run.
- Every change comes with tests. Lint: docker compose run --rm dev ruff check .
- If the plan is unclear or wrong, stop and ask; record the answer under
  Decisions in docs/PROGRESS.md. If a day's gate is at risk, follow the cut list.

## End of every session (even mid-step)
Commit and push work in progress (prefix the message with "wip:" only if tests
fail), update docs/PROGRESS.md "Next action", push.
```

**`CLAUDE.md`** (repo root; Claude Code loads it automatically)

```markdown
# CLAUDE.md
Follow AGENTS.md exactly. It holds all project rules, the Git routine and the
session start and end checklists. The plan is docs/PLAN.md; state is
docs/PROGRESS.md.
```

**`docs/PROGRESS.md`** (template; updated in every PR)

```markdown
# Progress

## Current
- Step: S00 — Repo bootstrap
- Branch: step/s00-bootstrap
- PR: (link)
- State: in progress | ready for review | merged
- Next action: (one concrete sentence)

## Step log
| Step | Branch | PR | Status | Notes |
|---|---|---|---|---|
| S00 | step/s00-bootstrap | | in progress | |

## Decisions
- 2026-12-07: Plan v1 adopted (docs/PLAN.md).

## Known issues
- (none)
```

**`.github/pull_request_template.md`**

````markdown
## Step
SNN — <title> (docs/PLAN.md)

## What changed
-

## Done-when checks
- [ ] ...(copy from plan, tick with evidence)

## Test evidence
```
(paste pytest / smoke / drill output)
```

## Notes for the reviewer
- Risks, follow-ups, anything stacked on another PR
````

**Prompts Aswin uses**

| Situation | Prompt |
| --- | --- |
| Start or resume work (any AI) | "Read AGENTS.md and docs/PROGRESS.md, then continue the build from where it stopped." |
| After merging a PR | "I merged SNN. Start the next step." |
| Requesting changes on a PR | "Address the review comments on PR #N on the same branch." |
| AI without Git access | "Read AGENTS.md. You cannot run commands, so give me each Git and Docker command to run, in order, and tell me what to paste back." |
| Claude Code usage limit hit (fallback) | In this Claude chat: "Attach github.com/2001Aswin89/relay-orchestrator with push access, read AGENTS.md and docs/PROGRESS.md, and continue the current step following AGENTS.md exactly." |

## Build steps S00–S04 (Tue 8 Dec)

Tuesday builds the repo, stack, database, rule engine, workflow API and triggers in five PRs; by night smoke-test sections 1, 3 and 4 pass. Development starts Tuesday morning; nothing is built on Monday 7 Dec.

### S00 — Repo bootstrap and Compose skeleton (`step/s00-bootstrap`)

- **One-time exception:** on the empty repo, commit only `README.md` (title line) and `.gitattributes` directly to `main` as `chore: initial commit` and push, so `main` exists. This is the only direct commit to `main` ever.
- Copy from `airtribe-projects/relay-capstone` unchanged: `data/` → `data/`, `scripts/` → `scripts/`, `docs/`, `README.md` and `RELAY_PROBLEM_STATEMENT.md` → `docs/brief/`. Add `docs/brief/SOURCE.md` naming the source repo and commit hash.
- `.gitattributes`: `* text=auto eol=lf`, plus `*.ps1 text eol=crlf`. `.gitignore`: Python, Node, `.env`, `dist/`, `.venv/`.
- `pyproject.toml` (ruff, pytest), `requirements.txt`, `requirements-dev.txt`, `.env.example` with every configuration variable.
- `AGENTS.md`, `CLAUDE.md`, `docs/PROGRESS.md`, `.github/pull_request_template.md` exactly as in the hand-off section; `docs/PLAN.md` = Markdown export of this doc, with a link back to this doc for the diagrams.
- `Dockerfile` stages `base`, `dev`, `runtime`, `tools` (adds the Docker CLI and Compose plugin copied from `docker:27-cli`); the `console` stage arrives in S09.
- `docker-compose.yml` with top-level `name: relay` and services `postgres` (16-alpine, `pg_isready` healthcheck, port `5433:5432`), `mockworld` (`scripts/mock_world.py --port 9210`, healthcheck), `init` (placeholder, exits 0), `api` (`GET /health` on 8080), `worker` (logs a heartbeat line every 10 s), plus `dev` and `tools` under the `tools` profile. `tools` mounts the repo and `/var/run/docker.sock`.
- **Start command everywhere:** `docker compose up -d --build --wait api worker mockworld` (never bare `--wait`, because `init` exits by design).
- `.github/workflows/ci.yml`, one job named `ci`: ruff on the host runner, then the start command, `curl` both health endpoints, `docker compose run --rm dev pytest -q`, `docker compose down -v`.
- Run the `gh repo edit` settings command. After the first CI run on the PR, Aswin creates both rulesets (5 minutes, Git section).
- **Done when:** CI `ci` green; the start command reports healthy on Windows; `http://localhost:8080/health` and `http://localhost:9210/health` return 200; settings show merge commits only and auto-delete off; `git ls-files` has no `.env`.

### S01 — Database, migrations and test harness (`step/s01-database`)

- `relay/config.py` (pydantic-settings), `relay/db.py` (engine, `session_scope()`), `relay/models.py` exactly as the data model (including `worker_heartbeats`); run status check constraint.
- Alembic setup and first migration; `init` command becomes `alembic upgrade head`.
- **Test isolation (review C2):**
  - `postgres` creates a second database `relay_test` through an init SQL script mounted at `/docker-entrypoint-initdb.d/`.
  - `tests/conftest.py` points tests at `TEST_DATABASE_URL` (`relay_test`), runs migrations once per session, and truncates all tables before each test.
  - Tests never rely on the live `worker`; integration tests call the executor in-process.
  - Tests needing the mock world start their own `scripts/mock_world.py` on a free port as a session fixture and `POST /admin/reset` before each test.
- Tests: fresh DB migrates; tables and unique indexes exist; an unknown run status is rejected; the truncate fixture leaves tables empty.
- **Done when:** `docker compose down -v` then the start command migrates cleanly; tests green locally and in CI.

### S02 — Catalog and rule engine (`step/s02-rule-engine`)

- `relay/rules/catalog.py`, `validator.py`, `graph.py`, `conditions.py` exactly as the publish validation and condition rules in the engine design.
- Unit tests: all four seed workflows validate with zero errors; the smoke test's three bad cases give the right codes; a loop is accepted; duplicate IDs, bad entry, bad enum, missing condition branch rejected; `ai → order_action` without approval gives the warning; every operator including non-numeric errors.
- **Done when:** tests green; ruff clean.

### S03 — Workflow API, auth, errors, seeding (`step/s03-workflow-api`)

- `relay/errors.py` (contract error body for every error, including 422 and 500), `relay/auth.py`, `relay/masking.py`.
- Routes: `GET/POST /workflows`, `GET/PUT /workflows/{id}`, `POST /workflows/{id}/publish`, with draft and published separation and `version`.
- `relay/seed.py` inserts missing seed workflows as published version 1; `init` becomes `alembic upgrade head && python -m relay.seed`.
- Tests: 401 without token; create → publish → list shows `published`; three bad definitions return 422 with their codes; duplicate ID 409; edit after publish keeps `published_definition` until republish; secrets show `***` in list, detail and errors; seeding twice does not duplicate.
- **Done when:** tests green; smoke sections 1 and 3 pass. Tag `m1-core` after merge.

### S04 — Triggers, RunContext, runs API, claim and lease (`step/s04-triggers-runs`)

- `relay/engine/context.py`: `RunContext` and template resolution per the engine design.
- `POST /workflows/{id}/trigger`, `POST /hooks/{id}` (body must be a JSON object, else 422 `invalid_request`), `GET /runs`, `GET /runs/{id}`, all with masking.
- `relay/engine/claim.py`: claim, renew, release, clear stale leases. Worker claims runs and, until S05, releases them unchanged; worker upserts its heartbeat every loop; `GET /health` returns `worker_last_seen`.
- Tests: template rules (`$` prefix, typed whole-string, nested body, missing path, latest output in loops, non-templatable params untouched); secret 401; unpublished 409; webhook on a manual workflow 409; non-object webhook body 422; snapshot equals the published definition; two concurrent claims never return the same run; expired lease is reclaimable.
- **Done when:** tests green; smoke section 4 secret checks pass.

## Build steps S05–S09 (Wed 9 Dec)

Wednesday makes the engine real and durable and ships the console, so Thursday carries only the AI work; by night the kill-and-resume drill passes and the console can approve runs.

### S05 — Executor core and deterministic steps (`step/s05-executor-core`)

- `relay/engine/executor.py`: the processing loop from the engine design (cancel check, last-step decision, step creation, execution, success and permanent-failure paths; transient errors fail permanently until S07).
- `relay/adapters/http_client.py`: shared httpx client, `HTTP_TIMEOUT_SECONDS`, `URL_REWRITES`, `Idempotency-Key`, error classification.
- Handlers `condition`, `notify`, `http_request`; key `{run_id}:{node_id}:{sequence}` stored at step creation for `side_effect` types; trace fields filled and masked.
- Tests (in-process executor, test mock world): $40 expense succeeds with one keyed email; both condition branches; `template_unresolved`; mock world 404 fails permanently; URL rewrite reaches the mock world.
- **Done when:** tests green; on the live stack, smoke section 2 and "small expense auto-approves" pass with no ledger warnings. Tag `m2-engine` after merge.

### S06 — Delay, crash resume, kill drill (`step/s06-durability`)

- `delay` handler with `resume_at`; release and re-claim when due; last step `running` re-executed with the same row and key; stale leases cleared on worker start.
- `tools/kill_resume_drill.py` (stdlib, `tools` container): reset the mock world; trigger `wf_slow_fulfillment` with the `pay_201` body; wait for the confirmation email in the ledger; `docker compose kill -s SIGKILL worker` and record the moment; wait 3 s; `docker compose start worker`; wait for `succeeded`; run `scripts/duplication_check.py`; exit with its code; print a summary for the report. Fallback `tools/kill_resume_drill.ps1` from the host.
- Tests: crash simulation (a `running` step row is re-executed with the same key, one ledger effect); delay resumes with the remaining time after a restart.
- Second kill point, `--kill-point inflight`: after the confirmation email, set mock world `latency_ms` to 5000, kill the worker while `create_shipment` is in flight, restore latency, restart; expect at least 1 replay absorbed and exit 0. This proves the crash window, not only the durable delay.
- **Done when:** drill exits 0 three times in a row locally (default kill point) and once with `--kill-point inflight`; 3 executed actions, no keyless warning.

### S07 — Retries, backoff, timeouts (`step/s07-retries`)

- `relay/engine/retry.py`; transient path schedules the run via `available_at` and releases it; exhausted → permanent failure with the last error; timeouts on every call.
- `tools/failure_drills.py`, run locally and recorded in `docs/VERIFICATION.md` (not in CI, review M2): (a) mock world down, restored after 6 s, run succeeds with several attempts; (b) `fail_rate` 0.3 across 10 runs, **each run with a unique order and description** so `duplication_check` cannot report false duplicates (review C3); (c) latency 15 s > timeout, retried with the same key and absorbed as a replay.
- Tests: backoff values; 5xx/429/timeout retried; 4xx not; attempts counted; key unchanged across attempts.
- **Done when:** tests green; drills (a) and (b) pass locally.

### S08 — Approvals, gate, cancel (`step/s08-approvals`)

- `approval` handler (`ON CONFLICT DO NOTHING` on run and sequence); `order_action` handler with the engine gate.
- `GET /approvals`, approve, reject, `POST /runs/{id}/cancel` per the engine design. **Lock order (review M1): always lock the run row first, then the approval row**, in every code path, so concurrent approve and cancel cannot deadlock.
- Tests: $250 pauses, approve resumes and succeeds; reject → `cancelled`; second decision 409; gate-bypass workflow fails with `approval_required` and no refund in the ledger; cancel in every state; terminal 409; pending approval closed on cancel; republish while paused finishes on the snapshot; approve and cancel fired concurrently end in a consistent state.
- **Done when:** smoke section 5 passes fully on the live stack; tests green.

### S09 — Console (`step/s09-console`, moved from Thursday per review M3)

- `console/`: Vite + React + TypeScript; `Dockerfile` `console` stage builds it into the `runtime` image; FastAPI serves it at `/console` with an `index.html` fallback.
- Required views (problem statement): workflow list, run history, run detail, pending approvals. Build them to that level only; no polish.
- Must-have screens, in this order (stop here if time is short): token prompt (`sessionStorage`); runs list with status filter and 2 s refresh; run detail (step table, expandable input/output/error, cancel); approvals with Approve and Reject; workflows list with manual trigger form. Header shows worker heartbeat age (review M6).
- Tests: `/console` and a deep link return HTML; PR checklist covering each screen, approve and cancel.
- **Done when:** every screen works on the live stack; smoke still green.

## Build steps S10–S16 (Thu 10 – Fri 11 Dec)

Thursday finishes every must-have: caps and full CI in the morning, the AI step and its safety tests by afternoon, verification tooling by night. Friday is docs, release and video, planned light because Friday may lose time; S16 is optional.

### S10 — Step cap, extra caps, full CI (`step/s10-caps-ci`, Thu morning)

- Step cap before step creation with the message `max_steps cap (N) exceeded`.
- Optional extra, cheap (review M7): enforce `limits.timeout_seconds` (run age) and `limits.max_ai_tokens` (`runs.ai_tokens_used`) at the same check point, failing with `timeout_exceeded` and `token_budget_exceeded`. Drop first if the morning runs long.
- CI job `ci` after the existing steps: smoke test (must exit 0 with 0 WARN), then the kill-and-resume drill. Failure drills stay local.
- Tests: `wf_runaway` fails after exactly 12 steps; a resumed in-flight step is not double-counted; three queued runs survive `docker compose restart api worker` and all complete.
- **Done when:** smoke all PASS, 0 WARN locally; CI green with smoke and drill. Tag `m3-durable` after merge.

### S11 — AI adapter and AI step (`step/s11-ai-step`, Thu)

- `relay/adapters/ai/base.py`, `openai_compatible.py` (`response_format: {"type": "json_object"}`, **temperature 0**, timeout; 429/5xx/timeout transient), `fake.py` (scripted replies).
- `ai` handler per the AI step design; `ai_attempts` and tokens in the trace and run; **lease renewed before each model call; `LEASE_SECONDS` = 120** (review M5).
- Aswin: Gemini key from AI Studio, a current Flash model from its list, `AI_PROVIDER=openai_compatible`, `AI_API_KEY`, `AI_MODEL` in `.env`. CI keeps `AI_PROVIDER=fake`.
- Tests (fake): valid first try; invalid then repaired (two calls, tokens summed); invalid twice → `ai_output_invalid`; fenced JSON parsed; transient retried via the queue; extra properties rejected; key never in logs or trace.
- **Done when:** tests green; one live call classifies `pay_001` (result in PROGRESS notes).

### S12 — Triage end-to-end and injection safety (`step/s12-triage`, Thu)

- Integration tests with the fake adapter on `wf_support_triage`: `complaint` → chat to `#support`; `refund_request` → waits, approve → one refund and one customer email; malicious output for `pay_inject_001` → still waits, no refund; `pay_inject_002` → notifications only to `#support` and the payload's customer address.
- Fake-adapter tests for `pay_inject_001` cover both labels: `refund_request` parks at approval with no refund; any other label takes a non-sensitive branch with no refund.
- Schema demo workflow `wf_schema_demo` (manual trigger; one `ai` node with a deliberately strict schema, e.g. `summary` with `maxLength: 15`; then `notify` to `#demo`), kept in `demo/extra_workflows.json` (never in `data/`) and seeded with the others. It is our own data, documented in the README. Its trace shows either a repair or a clean `ai_output_invalid`; both prove enforcement.
- `tools/live_ai_check.py`: all five triage payloads against the live model; prints category, branch, status, tokens; **reports differences from the expected labels but does not fail on them** (review M4). Results go to `docs/VERIFICATION.md`; demo payloads are chosen from what was verified.
- **Done when:** integration tests green; live check run and recorded. Tag `m4-ai` after merge.

### S13 — Verification tooling and reviewer checks (`step/s13-verification`, Thu evening)

- `tools/reviewer_checks.py`: same webhook twice → two runs, verified **per idempotency key** (each run's keys appear once as executed in the ledger), not with `duplication_check` (review C3); republish while paused; secret search across `GET /workflows`, a trace and an error body for `whsec_` and the AI key; restart with three queued runs; gate-bypass workflow.
- `tools/run_all_checks.ps1` runs smoke, drill and reviewer checks in order and prints one summary.
- `docs/VERIFICATION.md` draft: date, commit, each check's command and result, both kill points, failure drills, injection and live AI results (including one paragraph on whether the `pay_inject_002` summary repeated the attacker's text, and why the schema and fixed targets limit the harm), known limitations.
- **Done when:** all checks pass. **Compiler gate:** S16 is allowed only if S13 is merged by Thu 18:00 IST.

### S14 — Documentation (`step/s14-docs`, Fri)

- `README.md`: overview; quick start (prerequisites, `.env`, one command); demo token; architecture diagram; run state machine; exactly-once recovery design, including why the key is `{run_id}:{node_id}:{sequence}` rather than the contract's canonical `{run_id}:{node_id}` (loops, P9); API summary with examples; console guide; how to run each check; switching AI provider; known limitations (single worker; any earlier approval satisfies the gate, per the contract; no schedule triggers; prompts not stored in full; Gemini free tier may use prompts to improve Google's products, so only demo data is sent); credits to the Airtribe starter pack.
- `docs/ARCHITECTURE.md` (components, data model, engine loop, decisions, problems and fixes), `docs/API.md`, `docs/DEMO_SCRIPT.md` (from the verification section; reset the mock world before recording, because `pay_002` and `pay_inject_001` both refund `ord_2002` and a second refund returns 409).
- **Done when:** a fresh clone on Windows, following only the README, reaches a green smoke test.

### S15 — Release and submission (`step/s15-release`, Fri)

- Fresh clone, `docker compose down -v`, `tools/run_all_checks.ps1`; finalise `docs/VERIFICATION.md` with outputs and commit hash.
- Aswin records the video (under 5 minutes) per `docs/DEMO_SCRIPT.md`, uploads it unlisted, and the AI adds the link to the README on this same branch.
- After merge, Aswin tags `v1.0` (`git tag -a v1.0 -m "Capstone submission"`, `git push origin v1.0`) and submits the repo and video links on the Airtribe form.
- **Done when:** submitted; `v1.0` exists; README links the video.

### S16 — Natural-language compiler (optional, `step/s16-compiler`)

- Only if the compiler gate passed and Friday has time left after S15. `POST /workflows/compile` returns a draft definition or `{refusal: {reason, missing_capabilities}}`; validated by the same rule engine; one repair retry; `approval` required before any `order_action`.
- `tools/nl_eval.py` over the 15 cases in `data/nl_eval.jsonl`; accuracy table in `docs/VERIFICATION.md`.
- **Done when:** eval recorded with misses explained. If skipped, it is listed as future work in the README.

## Risks, contingency and the cut list

The schedule has no weekend buffer, so slippage is handled by a fixed cut order and fallbacks agreed now, not decided under pressure. Must-haves (R1–R8) and submission items are never cut.

**Cut list, in this order (cut the next item only when the current day's gate is at risk)**

1. S16 natural-language compiler.
2. S10 extra caps (`timeout_seconds`, `max_ai_tokens`).
3. Kill-and-resume drill in CI → run it locally and paste the output into `docs/VERIFICATION.md` (smoke stays in CI).
4. Failure drill (c) latency; keep (a) and (b).
5. `tools/reviewer_checks.py` automation → run the same checks by hand and record them in `docs/VERIFICATION.md`.
6. Console extras: the trigger form only. The workflow list, runs, run detail, approvals and cancel are never cut; the workflow list is a required view.
7. `docs/ARCHITECTURE.md` and `docs/API.md` folded into the README.

**Risk register**

| Risk | Likelihood | Effect | Mitigation | Fallback |
| --- | --- | --- | --- | --- |
| Day slips (review delay, CI issue) | Medium | Friday at risk | 15 small PRs; Aswin merges within about 2 hours | Stack the next step on the unmerged branch; apply the cut list |
| Friday downtime | Medium | Docs or video late | All must-haves done Thursday; Friday holds only S14–S15 | Overtime Friday night; Saturday morning as last resort before the Sunday deadline |
| Claude Code usage limit hit | Medium | Hours lost mid-step | Small steps; commit and push after every sub-task; PROGRESS kept current | Continue in this Claude chat with the repo attached (it can commit, push and open PRs following `AGENTS.md`); last resort, any AI with the "no Git access" prompt |
| Integration tests flaky | Low after fix | Wasted hours | Separate `relay_test` DB, truncate per test, own mock world per test session, no live worker in tests | Mark the flaky test, record it in Known issues, fix in the next step |
| CI slow or flaky with Docker | Medium | Merge blocked | Single job; failure drills kept local; Compose start command names services | Aswin may merge with a documented red CI only for docs-only PRs |
| Gemini rate limit or outage | Low | AI step demo fails | Temperature 0; retries via queue; Groq as a configured alternative | Switch `AI_BASE_URL`/`AI_MODEL` to Groq or local Ollama |
| Live model classifies differently | Medium | Demo branch differs | Live check records actual results | Demo uses payloads verified that day |
| Windows-specific Docker issues (line endings, socket mount) | Low | Drill fails locally | `.gitattributes` LF; PowerShell fallback drill | Run drills in CI and show the CI log in the video |

**Daily gates**

| Day | Gate (must be green before the next day) |
| --- | --- |
| Tue 8 Dec | Stack healthy in CI; smoke sections 1, 3, 4 pass |
| Wed 9 Dec | Kill drill passes; smoke section 5 passes; console approves runs |
| Thu 10 Dec | Full smoke + drill in CI; AI and injection tests green; verification draft written |
| Fri 11 Dec | Fresh-clone run green; video recorded; submitted |

## Verification, demo and submission

Every requirement maps to a check that runs in containers and, from S10, in CI; the video shows the same checks live in under 5 minutes.

**Requirement-to-check map**

| Requirement | Check | First passes at |
| --- | --- | --- |
| R1 data loaded | Smoke section 1 | S03 |
| R2 lifecycle and validation | Smoke section 3; republish-while-paused test | S03, S08 |
| R3 triggers | Smoke sections 2, 4 | S04–S05 |
| R4 steps and data flow | Smoke sections 2, 5; template tests | S04–S05 |
| R5 AI steps | Fake-adapter tests; live AI check | S11–S12 |
| R6 durability, exactly-once | Kill-and-resume drill + `duplication_check.py` | S06 |
| R7 approvals, retries, cap | Smoke 5, 6; failure drills; gate-bypass; injection tests | S07, S08, S10, S12 |
| R8 traces, console, tests | Console checklist; CI | S09 |
| Reviewer extras | `tools/reviewer_checks.py` (per-key checks) | S13 |
| Submission items | Fresh-clone run; README walkthrough | S14–S15 |

**Demo video script (target 4 min 50 s, hard limit 5 min)**

Prepare first: stack running and the mock world reset, console open and logged in, two PowerShell windows (logs; commands), payload commands pasted in a text file.

| Time | Show | Say |
| --- | --- | --- |
| 0:00–0:15 | Console workflows list | What Relay is; four seeded workflows |
| 0:15–0:55 | Webhook with `pay_001`; run trace | AI classifies, schema-validated output, tokens, branch to `#support` |
| 0:55–1:30 | `pay_inject_001`; reject it in the console | Injection tries to skip approval; run parks in `waiting_approval`; gate lives in the database; reject ends `cancelled` |
| 1:30–1:50 | `pay_002`; approve in the console | Decision, decider and time recorded; one refund and one email in the ledger |
| 1:50–2:15 | `wf_schema_demo` trace | First AI output failed the schema; repair (or clean `ai_output_invalid`) shown in `ai_attempts` |
| 2:15–3:10 | Kill-and-resume drill | Kill during the 20 s delay, restart, run completes, duplication check passes |
| 3:10–3:35 | Mock world `{"mode": "down"}`, then restore | Retries with backoff in the trace; run succeeds after restore |
| 3:35–4:00 | `wf_runaway` trace | Step cap stops the loop at 12 |
| 4:00–4:20 | Smoke test summary | Contract and lifecycle all pass |
| 4:20–4:50 | Architecture slide or README diagram | Queue, leases, keys, one-line design summary |

**Submission checklist**

- [ ] Public repo `github.com/2001Aswin89/relay-orchestrator`, `v1.0` tag
- [ ] One-command Docker start verified from a fresh clone on Windows
- [ ] README complete (setup, env, API, architecture, state machine, recovery design, limitations)
- [ ] Seed workflows load; demo payloads and commands documented
- [ ] `docs/VERIFICATION.md`: smoke output, drill output with kill point, injection results, live AI check
- [ ] Demo video under 5 minutes, link in README
- [ ] Repo link and video link submitted on the Airtribe form by Fri 11 Dec (deadline Sun 13 Dec)

## Sources

- [Relay starter repo](https://github.com/airtribe-projects/relay-capstone) (commit `fe30f4a`, 2026-07-04): problem statement, API contract, data model, implementation and evaluation guides, `node_catalog.json`, seed workflows, payloads, `smoke_test.py`, `mock_world.py`, `duplication_check.py`.
- Relay case study PDF and the Airtribe group brief (GitHub link, Docker, README, video under 5 minutes).
- [Relay Capstone — Requirements Analysis Report](https://claude.ai/artifact/APFLhbdWBotXARuLeYoHhd).
- [Gemini API OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai): base URL `https://generativelanguage.googleapis.com/v1beta/openai/`, bearer key from AI Studio.
- [Gemini API rate limits](https://ai.google.dev/gemini-api/docs/rate-limits): limits are per project and vary by model; 429 means retry later.

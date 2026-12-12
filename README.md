# Relay — AI workflow orchestrator

Relay runs JSON-defined workflows that mix deterministic steps (conditions, HTTP calls,
notifications, order actions, delays), AI steps with schema-checked output, and human
approval gates. A run survives a worker crash at any point and resumes from its last
completed step without repeating a side effect.

Built for the Airtribe capstone on the
[Relay starter pack](https://github.com/airtribe-projects/relay-capstone) (commit `fe30f4a`).

- [Architecture](docs/ARCHITECTURE.md): components, data model, engine loop, decisions, problems and fixes
- [API reference](docs/API.md): every route with examples
- [Testing strategy](docs/TESTING_STRATEGY.md): test layers, risks covered, mapping to the evaluation guide
- [Verification](docs/VERIFICATION.md): results of every check, the drills, and the live AI run
- [Demo script](docs/DEMO_SCRIPT.md): the five-minute walkthrough

## Quick start (Windows, macOS or Linux)

Prerequisites: Docker Desktop (Compose v2) and Git. No host Python or Node is needed;
everything runs in containers.

```powershell
git clone https://github.com/2001Aswin89/relay-orchestrator.git
cd relay-orchestrator
Copy-Item .env.example .env
docker compose up -d --build --wait api worker mockworld
```

On macOS or Linux use `cp .env.example .env`.

That starts PostgreSQL, the mock world (`:9210`), a one-shot `init` (migrations and seed
workflows), the API (`:8080`) and the worker. Then:

- Console: <http://localhost:8080/console> — sign in with the demo token `relay-demo-token`
- Health: <http://localhost:8080/health>
- Smoke test:

```powershell
docker compose --profile tools run --rm tools python scripts/smoke_test.py --url http://api:8080 --token relay-demo-token --world http://mockworld:9210
```

Expected last line: `28 passed, 0 warnings, 0 failed`.

The default `.env` uses the built-in `fake` AI provider, so nothing leaves your machine
and no key is needed. See [Switching the AI provider](#switching-the-ai-provider).

Stop with `docker compose down` (add `-v` to wipe the database).

## Architecture

```mermaid
flowchart LR
    client[Console / curl / webhook sender] -->|REST + bearer token| api[API<br/>FastAPI]
    api -->|insert run status=queued| db[(PostgreSQL<br/>runs = queue)]
    worker[Worker<br/>engine loop] -->|claim FOR UPDATE SKIP LOCKED<br/>lease + heartbeat| db
    worker -->|Idempotency-Key| world[Mock world<br/>orders, email, chat, ledger]
    worker -->|JSON schema in prompt| ai[AI provider<br/>fake or OpenAI-compatible]
```

- **API** validates and stores workflows, enqueues runs, serves traces, approvals and the console.
  Triggers only enqueue; they never execute a step.
- **Worker** claims one run at a time from the `runs` table, executes steps, and records
  every step before and after it acts.
- **PostgreSQL** is the single source of truth and the queue. There is no broker.
- **Mock world** (provided) stands in for the shop's systems and records every call in a ledger.

### Run state machine

```mermaid
stateDiagram-v2
    [*] --> queued: trigger / webhook
    queued --> running: worker claims
    running --> running: delay or retry (lease released until due)
    running --> waiting_approval: approval node
    waiting_approval --> running: approve (claimable again)
    waiting_approval --> cancelled: reject
    running --> succeeded: last node done
    running --> failed: step error / cap exceeded
    queued --> cancelled: cancel
    running --> cancelled: cancel
    waiting_approval --> cancelled: cancel
```

The six statuses are exactly the contract's: `queued`, `running`, `waiting_approval`,
`succeeded`, `failed`, `cancelled`.

## Exactly-once recovery design

The engine rule is **persist, then act; persist, then advance**.

1. Before a step runs, its row is committed as `running` with a fixed sequence number and
   idempotency key `{run_id}:{node_id}:{sequence}`.
2. The side effect is sent with that key in the `Idempotency-Key` header.
3. The result is committed, then the run moves to the next node in a separate commit.

If the worker dies anywhere in between, its lease (120 s) expires, or a restarted worker
clears stale leases at start. The next worker finds the step still `running` and re-sends
it **with the same key**. The mock world (like Stripe and most payment APIs) returns the
stored response instead of acting twice. Delays store `resume_at`, so a crash during a
20-second wait loses nothing.

**Why `{run_id}:{node_id}:{sequence}` and not the contract's `{run_id}:{node_id}`.**
A workflow can visit the same node twice (a loop). With `{run_id}:{node_id}` the second,
legitimate call would be absorbed as a replay of the first. The sequence is fixed when the
step row is created, so retries and resumes of one visit share a key, and separate visits
do not.

Verified by `tools/kill_resume_drill.py`: the worker is killed with SIGKILL during a delay
and during an in-flight HTTP call, and `scripts/duplication_check.py` exits 0 both times.

## Safety around AI

- The model only fills a JSON object that is validated against the node's schema
  (Draft 2020-12). Invalid output gets one repair call, then the step fails with
  `ai_output_invalid`.
- Customer text is delimited and marked untrusted in the prompt.
- Nothing the model returns can choose a target: channels, addresses, order ids and
  refund amounts come from the definition or the trigger.
- Nodes that move money (`order_action`) require an earlier approved approval in the run.
  The engine checks this itself at run time; the validator also warns at publish time
  (`approval_not_guaranteed`).
- Webhook secrets and the AI key are masked in every response and log.

## API summary

All routes except `/health`, `/hooks/{id}` and `/console` need `Authorization: Bearer <RELAY_API_TOKEN>`.
Errors are always `{"error": {"message", "code", "details"?}}`. Full reference: [docs/API.md](docs/API.md).

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | DB check and worker last-seen time |
| GET | `/workflows` | List workflows |
| GET | `/workflows/{id}` | Draft and published definitions (secrets masked) |
| POST | `/workflows` | Create a draft |
| PUT | `/workflows/{id}` | Replace the draft |
| POST | `/workflows/{id}/publish` | Validate and publish (4xx with problems if invalid) |
| POST | `/workflows/{id}/trigger` | Manual trigger, body `{"input": {...}}` → 202 `{"run_id"}` |
| POST | `/hooks/{id}` | Webhook trigger, header `X-Relay-Secret` → 202 `{"run_id"}` |
| GET | `/runs` | List runs (`workflow_id`, `status`, `limit`) |
| GET | `/runs/{id}` | Run trace with every step |
| POST | `/runs/{id}/cancel` | Cancel a run that is not finished |
| GET | `/approvals?status=pending` | Approval inbox |
| POST | `/approvals/{id}/approve` / `reject` | Decide an approval |

```powershell
curl.exe -s -X POST http://localhost:8080/hooks/wf_expense_approval -H "X-Relay-Secret: whsec_expense_774" -H "Content-Type: application/json" -d '{\"employee_email\":\"dev@example.com\",\"amount_usd\":250,\"description\":\"Team dinner\"}'
curl.exe -s http://localhost:8080/approvals?status=pending -H "Authorization: Bearer relay-demo-token"
```

## Console guide

Open <http://localhost:8080/console> and sign in with the API token.

- **Runs**: the latest runs with status, workflow and age; refreshes on its own. The header
  shows when the worker last checked in.
- **Run detail**: every step with status, attempt, idempotency key, input, output, error,
  and for AI steps the tokens and each attempt (including repairs). Cancel from here.
- **Approvals**: pending approvals with the rendered message; approve or reject.
- **Workflows**: each workflow, its status, and a form to trigger it manually with JSON input.

## Running the checks

| Check | Command |
|---|---|
| Everything, one summary | `powershell -ExecutionPolicy Bypass -File tools/run_all_checks.ps1` |
| Lint | `docker compose run --rm dev ruff check .` |
| Unit and integration tests | `docker compose run --rm dev pytest -q` |
| Smoke test | see [Quick start](#quick-start-windows-macos-or-linux) |
| Kill-and-resume drill | `docker compose --profile tools run --rm tools python tools/kill_resume_drill.py` (add `--kill-point inflight`) |
| Failure drills (outage, flaky, slow) | `docker compose --profile tools run --rm tools python tools/failure_drills.py a b c` |
| Reviewer checks | `docker compose --profile tools run --rm tools python tools/reviewer_checks.py` |
| Restart with queued runs | `docker compose --profile tools run --rm tools python tools/restart_check.py` |
| Live AI labels and injection safety | `python tools/live_ai_check.py` (stack running, real provider in `.env`) |

Tests use a separate `relay_test` database and their own mock world process, so they can
run while the stack is up. CI (GitHub Actions, job `ci`) runs lint, tests, smoke, the kill
drill and the restart check on every push.

## Switching the AI provider

One adapter speaks the OpenAI chat-completions protocol, which Gemini, Groq, OpenRouter and
Ollama all offer. Set these in `.env`, then `docker compose up -d api worker`:

```dotenv
AI_PROVIDER=openai_compatible
AI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
AI_API_KEY=<your key>
AI_MODEL=gemini-3.5-flash-lite
```

`AI_PROVIDER=fake` (the default) needs no key: it returns schema-valid output and is what
the tests and CI use. Model calls run at temperature 0 with JSON output; 429 and 5xx
responses and timeouts are retried through the queue with backoff.

## Demo data

- `data/` and `scripts/` are the starter pack's files, unchanged.
- `demo/extra_workflows.json` is ours: `wf_schema_demo`, an AI step with a deliberately
  strict schema (summary of at most 15 characters) that shows a repair or a clean
  `ai_output_invalid` in the trace. It is seeded with the others.

## Known limitations

- **Single worker.** Claiming is safe for many workers (`SKIP LOCKED` plus leases), but only
  one was tested and deployed.
- **The gate is run-wide.** Any earlier approved approval in the run satisfies an
  `order_action`, as the contract describes. Per-node gates are future work.
- **No schedule triggers**; only manual and webhook.
- **Prompts are not stored in full.** The trace keeps outputs, tokens and each attempt's
  validation result, not the full prompt text.
- **`limits.timeout_seconds` is not enforced**, because it would fail runs that are rightly
  waiting for a human. `max_steps` and `max_ai_tokens` are enforced.
- **Gemini free tier** may use prompts to improve Google's products, so only the starter
  pack's demo data is sent to it.
- The natural-language workflow compiler (Good To Have) is not built.

## Credits

The problem statement, API contract, data model, node catalog, seed workflows, sample
payloads, `smoke_test.py`, `mock_world.py` and `duplication_check.py` come from the Airtribe
[Relay starter pack](https://github.com/airtribe-projects/relay-capstone). The originals are
in `docs/brief/`, `data/` and `scripts/`.

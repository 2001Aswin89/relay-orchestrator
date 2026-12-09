# Testing strategy

Relay is judged on behaviour under contract checks, crashes and hostile input
(`docs/brief/docs/EVALUATION_GUIDE.md`). The tests are layered so that each risk is caught
by the cheapest test that can catch it. Results go in `docs/VERIFICATION.md`.

## Layers

| Layer | What it is | Where | Runs in CI |
|---|---|---|---|
| 1. Unit | Pure logic, no database or network: validator, conditions, templates, HTTP error classification, retry backoff, AI output parsing and repair | `tests/unit/` | Yes |
| 2. Integration | API and engine against a real Postgres (`relay_test`) and an in-process mock world; executor called directly, so crashes can be simulated between commits | `tests/integration/` | Yes |
| 3. Contract | The starter pack's smoke test against the running stack | `scripts/smoke_test.py` | Yes (must be 0 FAIL, 0 WARN) |
| 4. Durability | Kill the worker with SIGKILL during a delay and during an in-flight call; `duplication_check.py` must exit 0 | `tools/kill_resume_drill.py` | Yes (delay kill point) |
| 5. Resilience | Mock world down, 30 % failure rate, slow responses past the timeout | `tools/failure_drills.py` | No, run locally (slow) |
| 6. Reviewer checks | Double webhook, republish while paused, gate bypass, secret search, restart with queued runs | `tools/reviewer_checks.py`, `tools/restart_check.py` | Restart check yes; rest local |
| 7. Live AI | The five triage payloads against the real model; labels reported, safety enforced | `tools/live_ai_check.py` | No (needs a key) |

Layers 1 and 2 hold 268 tests in total. The fake AI adapter makes layers 1 to 6 deterministic and free; only layer 7 touches a real model.

## Risks and the tests that cover them

| Risk | Covered by |
|---|---|
| A side effect runs twice after a crash or retry | `test_durability.py`, `test_retries.py`, kill drill (both kill points), failure drills b and c, double-webhook check |
| Money moves without a human | `test_approvals.py`, `test_triage.py` (injection with any label, extra `approved` field), gate-bypass check |
| The model steers targets or leaks secrets | `test_triage.py` (fixed targets, delimited payload), secret search, live check on `pay_inject_002` |
| Invalid AI output gets through | `test_ai_handler.py`, `test_ai_step.py` (one repair, then `ai_output_invalid`), `wf_schema_demo` |
| Runaway or costly runs | `test_caps.py` (`max_steps`, `max_ai_tokens`) |
| Contract drift (routes, error shape, statuses) | smoke test, `test_workflows_api.py`, `test_triggers_runs.py` |
| A paused run changes when the workflow is edited | `test_workflows_api.py`, republish-while-paused check |
| Two workers or a dead worker leave runs stuck | `test_claim.py` (SKIP LOCKED, leases, stale lease cleanup), restart check |
| The console breaks | `test_console.py` (served at `/console`), manual check in a browser |

## Mapping to the evaluation guide

| Evaluation item | Evidence |
|---|---|
| 1. Smoke test | 28 passed, 0 warnings, 0 failed, in CI on every push |
| 2. Kill-and-resume drill | `kill_resume_drill.py`, delay and in-flight, `duplication_check` exit 0 (table in VERIFICATION) |
| 3. Manual failure drill: injection | `test_triage.py` + live check + demo video |
| 3. Outage, flaky world | `failure_drills.py` a and b, `test_retries.py` |
| 3. Step cap | smoke section 6, `test_caps.py` |
| 3. Schema enforcement | `test_ai_step.py`, `wf_schema_demo` run in the demo |
| Reviewer extras | `reviewer_checks.py`, 5 of 5 pass |
| 4. NL compiler eval | Not built (Good To Have) |

## When to run what

- **Every change:** `docker compose run --rm dev ruff check .` and `docker compose run --rm dev pytest -q` (about one minute).
- **Every push:** CI runs lint, tests, smoke, the kill drill and the restart check.
- **Before a release or the demo:** `tools/run_all_checks.ps1` from a fresh clone after
  `docker compose down -v`, then `failure_drills.py a b c` and `live_ai_check.py`; record
  the results and commit hash in `docs/VERIFICATION.md`.

## Test data rules

- Tests use their own database and mock world, and reset both per test, so they can run
  while the demo stack is up.
- Drills reset the mock world first and use a unique payload per run, so the
  duplication check never reports identical payloads from separate runs as duplicates.
- `data/` and `scripts/` from the starter pack are never edited; our extra workflow
  lives in `demo/`.

## Not covered

- More than one worker in production use (claiming is tested, a multi-worker soak is not).
- Load and performance.
- Browser automation for the console (checked by hand).
- Model quality beyond the five sample payloads; labels from a live model can vary.

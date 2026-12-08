# Progress

## Current
- Step: S14 — Documentation
- Branch: step/s14-docs (stacked on step/s13-verification)
- PR: https://github.com/2001Aswin89/relay-orchestrator/pull/15
- State: ready for review
- Next action: S15 release (Fri): fresh clone, `docker compose down -v`, `tools/run_all_checks.ps1`, finalise VERIFICATION; Aswin records the video per docs/DEMO_SCRIPT.md.

## Step log
| Step | Branch | PR | Status | Notes |
|---|---|---|---|---|
| S00 | step/s00-bootstrap | [#1](https://github.com/2001Aswin89/relay-orchestrator/pull/1) | ready for review | Stack healthy; CI green; repo settings applied |
| S01 | step/s01-database | [#2](https://github.com/2001Aswin89/relay-orchestrator/pull/2) | ready for review | 5 tables via Alembic 0001; relay_test DB; CI green |
| S02 | step/s02-rule-engine | [#3](https://github.com/2001Aswin89/relay-orchestrator/pull/3) | ready for review | relay/rules: catalog, validator, graph, conditions; CI green |
| S03 | step/s03-workflow-api | [#4](https://github.com/2001Aswin89/relay-orchestrator/pull/4) | ready for review | Workflow routes, auth, contract errors, masking, seed; smoke 1 and 3 PASS; CI green |
| S04 | step/s04-triggers-runs | [#5](https://github.com/2001Aswin89/relay-orchestrator/pull/5) | ready for review | Triggers, runs API, RunContext, claim/lease, heartbeat; smoke 1, 3, 4 PASS (Tuesday gate); 147 tests green |
| S05 | step/s05-executor-core | [#6](https://github.com/2001Aswin89/relay-orchestrator/pull/6) | ready for review | Executor loop, http client, condition/notify/http_request/delay handlers, step cap, gate; smoke 2, 4, small expense, 6 PASS; 172 tests green |
| S06 | step/s06-durability | [#7](https://github.com/2001Aswin89/relay-orchestrator/pull/7) | ready for review | Crash-resume tests; tools/kill_resume_drill.py: delay kill point PASS 3/3, inflight PASS (1 replay absorbed); 176 tests green |
| S07 | step/s07-retries | [#8](https://github.com/2001Aswin89/relay-orchestrator/pull/8) | ready for review | Queue-scheduled retries with backoff; failure drills a, b, c PASS (docs/VERIFICATION.md); 195 tests green |
| S08 | step/s08-approvals | [#9](https://github.com/2001Aswin89/relay-orchestrator/pull/9) | ready for review | Approval + order_action handlers, approvals API, reject, cancel; full smoke 28 PASS / 0 WARN / 0 FAIL; 217 tests green |
| S09 | step/s09-console | [#10](https://github.com/2001Aswin89/relay-orchestrator/pull/10) | ready for review | React console at /console: sign-in, runs, run detail + cancel, approvals, workflows + trigger, heartbeat; checked in a browser; smoke 28/0/0; 225 tests green |
| S10 | step/s10-caps-ci | [#11](https://github.com/2001Aswin89/relay-orchestrator/pull/11) | ready for review | Cap tests, token budget cap, CI runs smoke (0 WARN) + kill drill + restart check; 229 tests green |
| S11 | step/s11-ai-step | [#12](https://github.com/2001Aswin89/relay-orchestrator/pull/12) | ready for review | OpenAI-compatible + fake adapters, ai handler (validate, one repair, ai_output_invalid), tokens and ai_attempts in trace, lease renewed before model calls; 257 tests green; live call pending key |
| S12 | step/s12-triage | [#13](https://github.com/2001Aswin89/relay-orchestrator/pull/13) | ready for review | Triage e2e with fake model: complaint/question to #support, refund waits then 1 refund + 1 email; inject_001 never refunds without approval (any label, extra fields rejected); inject_002 notifies only #support; wf_schema_demo shows repair; tools/live_ai_check.py; 268 tests, smoke 28/0/0 |
| S13 | step/s13-verification | [#14](https://github.com/2001Aswin89/relay-orchestrator/pull/14) | ready for review | tools/reviewer_checks.py 5/5 PASS (double webhook per key, republish while paused, gate bypass, secret search, restart); tools/run_all_checks.ps1 all PASS; VERIFICATION.md draft |
| S14 | step/s14-docs | [#15](https://github.com/2001Aswin89/relay-orchestrator/pull/15) | ready for review | README (quick start, diagrams, recovery design, API, console, checks, AI provider, limitations, credits), docs/ARCHITECTURE.md, docs/API.md (real responses), docs/DEMO_SCRIPT.md; live AI check recorded |

## Decisions
- 2026-12-08: live model is `gemini-3.5-flash-lite` via the Gemini OpenAI-compatible endpoint; `gemini-3.8-flash` and `gemini-flash-latest` returned 503 (high demand) or timed out. Live check: no safety failures, 1 label difference (pay_001); recorded in docs/VERIFICATION.md.
- 2026-12-07: Plan v1 adopted (docs/PLAN.md).
- 2026-12-08: Plan v3 is the version in docs/PLAN.md. Repo created by Claude with Aswin's approval.
- 2026-12-08: Starter files copied from the starter commit's git blobs (LF), byte-identical to fe30f4a.

- 2026-12-08: Publish warning codes (not in the plan): `unreachable_node`, `approval_not_guaranteed`. Conditions compare non-strings in JSON form (250 equals "250", true equals "true").

- 2026-12-08: Structural problems at create/update return 422 with code `invalid_shape`; non-object JSON bodies return 422 `invalid_request`. `GET /health` now checks the DB and returns `worker_last_seen` (null until S04 writes heartbeats).

- 2026-12-08: Webhook check order: 404 unknown, 409 not published, 409 not webhook, 401 secret, then 422 body (body is only parsed after the secret passes). Run responses include both `id` and `run_id`. Trace responses also mask any occurrence of the webhook secret or AI key inside inputs and outputs.

- 2026-12-08: S05 also includes the basic `delay` handler (resume_at, release until due) and the step cap, because the executor loop needed them; S06 adds crash-resume tests and the kill drill, S10 the cap tests and extra caps. The approval gate check runs before handler lookup, so `order_action` without an approved approval already fails `approval_required`.

- 2026-12-08: In-flight drill waits latency + 2 s after the kill before restarting the worker, so the killed request finishes inside the mock world and the resumed call meets the stored key (the mock world stores keys only after it responds, P10).

- 2026-12-08: Drill (c) keeps the 15 s latency until the first timed-out call has finished in the mock world, then restores it; restoring earlier would let a retry execute before the first call stores its key (P10), which is a property of the mock world, not the engine.

- 2026-12-08: A decided approval step is stored as `succeeded` with output `{decision, decided_by}` for both approve and reject (the run, not the step, carries the rejection). Cancel marks in-progress (`running`/`waiting`) steps `failed` with code `cancelled`. `POST /runs/{id}/cancel` returns the run detail (200).

- 2026-12-08: S10 extra caps: `limits.max_ai_tokens` enforced (`token_budget_exceeded` when tokens used exceed the budget, so a 0 budget only blocks runs that actually used tokens). `limits.timeout_seconds` is NOT enforced: measured from run start it would fail runs that waited on a human approval longer than the limit (seed expense workflow has 300 s). Listed as a known limitation (cut-list item 2, partly applied).

- 2026-12-08: The default `fake` adapter (no key) builds a schema-valid object and picks the first enum value mentioned in the prompt, so key-less demos and CI behave plausibly. Tests script exact replies. AI provider errors map to `ai_timeout`, `ai_connection_error`, `ai_provider_unavailable` (429/5xx, retried) and `ai_provider_error` (other 4xx); a missing model fails the step with `ai_not_configured`, never the worker.

## Known issues
- GitGuardian flags the demo webhook secrets in the provided `data/seed_workflows.json` (unchangeable starter data). Needs Aswin's call: mark as false positive in GitGuardian, or add a `.gitguardian.yaml` ignore.

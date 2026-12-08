# Progress

## Current
- Step: S07 — Retries, backoff, timeouts
- Branch: step/s07-retries (stacked on step/s06-durability)
- PR: https://github.com/2001Aswin89/relay-orchestrator/pull/8
- State: ready for review
- Next action: Aswin merges #1–#8 in order; S08 (approvals, gate, cancel) starts stacked on step/s07-retries.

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

## Decisions
- 2026-12-07: Plan v1 adopted (docs/PLAN.md).
- 2026-12-08: Plan v3 is the version in docs/PLAN.md. Repo created by Claude with Aswin's approval.
- 2026-12-08: Starter files copied from the starter commit's git blobs (LF), byte-identical to fe30f4a.

- 2026-12-08: Publish warning codes (not in the plan): `unreachable_node`, `approval_not_guaranteed`. Conditions compare non-strings in JSON form (250 equals "250", true equals "true").

- 2026-12-08: Structural problems at create/update return 422 with code `invalid_shape`; non-object JSON bodies return 422 `invalid_request`. `GET /health` now checks the DB and returns `worker_last_seen` (null until S04 writes heartbeats).

- 2026-12-08: Webhook check order: 404 unknown, 409 not published, 409 not webhook, 401 secret, then 422 body (body is only parsed after the secret passes). Run responses include both `id` and `run_id`. Trace responses also mask any occurrence of the webhook secret or AI key inside inputs and outputs.

- 2026-12-08: S05 also includes the basic `delay` handler (resume_at, release until due) and the step cap, because the executor loop needed them; S06 adds crash-resume tests and the kill drill, S10 the cap tests and extra caps. The approval gate check runs before handler lookup, so `order_action` without an approved approval already fails `approval_required`.

- 2026-12-08: In-flight drill waits latency + 2 s after the kill before restarting the worker, so the killed request finishes inside the mock world and the resumed call meets the stored key (the mock world stores keys only after it responds, P10).

- 2026-12-08: Drill (c) keeps the 15 s latency until the first timed-out call has finished in the mock world, then restores it; restoring earlier would let a retry execute before the first call stores its key (P10), which is a property of the mock world, not the engine.

## Known issues
- GitGuardian flags the demo webhook secrets in the provided `data/seed_workflows.json` (unchangeable starter data). Needs Aswin's call: mark as false positive in GitGuardian, or add a `.gitguardian.yaml` ignore.

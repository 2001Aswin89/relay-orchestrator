# Progress

## Current
- Step: S04 — Triggers, RunContext, runs API, claim and lease
- Branch: step/s04-triggers-runs (stacked on step/s03-workflow-api)
- PR: https://github.com/2001Aswin89/relay-orchestrator/pull/5
- State: ready for review
- Next action: Aswin merges #1–#5 in order (tag m1-core after S03); S05 (executor core) starts from main or stacked on step/s04-triggers-runs.

## Step log
| Step | Branch | PR | Status | Notes |
|---|---|---|---|---|
| S00 | step/s00-bootstrap | [#1](https://github.com/2001Aswin89/relay-orchestrator/pull/1) | ready for review | Stack healthy; CI green; repo settings applied |
| S01 | step/s01-database | [#2](https://github.com/2001Aswin89/relay-orchestrator/pull/2) | ready for review | 5 tables via Alembic 0001; relay_test DB; CI green |
| S02 | step/s02-rule-engine | [#3](https://github.com/2001Aswin89/relay-orchestrator/pull/3) | ready for review | relay/rules: catalog, validator, graph, conditions; CI green |
| S03 | step/s03-workflow-api | [#4](https://github.com/2001Aswin89/relay-orchestrator/pull/4) | ready for review | Workflow routes, auth, contract errors, masking, seed; smoke 1 and 3 PASS; CI green |
| S04 | step/s04-triggers-runs | [#5](https://github.com/2001Aswin89/relay-orchestrator/pull/5) | ready for review | Triggers, runs API, RunContext, claim/lease, heartbeat; smoke 1, 3, 4 PASS (Tuesday gate); 147 tests green |

## Decisions
- 2026-12-07: Plan v1 adopted (docs/PLAN.md).
- 2026-12-08: Plan v3 is the version in docs/PLAN.md. Repo created by Claude with Aswin's approval.
- 2026-12-08: Starter files copied from the starter commit's git blobs (LF), byte-identical to fe30f4a.

- 2026-12-08: Publish warning codes (not in the plan): `unreachable_node`, `approval_not_guaranteed`. Conditions compare non-strings in JSON form (250 equals "250", true equals "true").

- 2026-12-08: Structural problems at create/update return 422 with code `invalid_shape`; non-object JSON bodies return 422 `invalid_request`. `GET /health` now checks the DB and returns `worker_last_seen` (null until S04 writes heartbeats).

- 2026-12-08: Webhook check order: 404 unknown, 409 not published, 409 not webhook, 401 secret, then 422 body (body is only parsed after the secret passes). Run responses include both `id` and `run_id`. Trace responses also mask any occurrence of the webhook secret or AI key inside inputs and outputs.

## Known issues
- GitGuardian flags the demo webhook secrets in the provided `data/seed_workflows.json` (unchangeable starter data). Needs Aswin's call: mark as false positive in GitGuardian, or add a `.gitguardian.yaml` ignore.

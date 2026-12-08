# Progress

## Current
- Step: S02 — Catalog and rule engine
- Branch: step/s02-rule-engine (stacked on step/s01-database)
- PR: https://github.com/2001Aswin89/relay-orchestrator/pull/3
- State: ready for review
- Next action: Aswin merges #1, #2, then S02; S03 (workflow API) starts stacked on step/s02-rule-engine.

## Step log
| Step | Branch | PR | Status | Notes |
|---|---|---|---|---|
| S00 | step/s00-bootstrap | [#1](https://github.com/2001Aswin89/relay-orchestrator/pull/1) | ready for review | Stack healthy; CI green; repo settings applied |
| S01 | step/s01-database | [#2](https://github.com/2001Aswin89/relay-orchestrator/pull/2) | ready for review | 5 tables via Alembic 0001; relay_test DB; CI green |
| S02 | step/s02-rule-engine | [#3](https://github.com/2001Aswin89/relay-orchestrator/pull/3) | ready for review | relay/rules: catalog, validator, graph, conditions; 73 tests green |

## Decisions
- 2026-12-07: Plan v1 adopted (docs/PLAN.md).
- 2026-12-08: Plan v3 is the version in docs/PLAN.md. Repo created by Claude with Aswin's approval.
- 2026-12-08: Starter files copied from the starter commit's git blobs (LF), byte-identical to fe30f4a.

- 2026-12-08: Publish warning codes (not in the plan): `unreachable_node`, `approval_not_guaranteed`. Conditions compare non-strings in JSON form (250 equals "250", true equals "true").

## Known issues
- GitGuardian flags the demo webhook secrets in the provided `data/seed_workflows.json` (unchangeable starter data). Needs Aswin's call: mark as false positive in GitGuardian, or add a `.gitguardian.yaml` ignore.

# Progress

## Current
- Step: S00 — Repo bootstrap
- Branch: step/s00-bootstrap
- PR: https://github.com/2001Aswin89/relay-orchestrator/pull/1
- State: ready for review
- Next action: Aswin merges S00 and creates the two rulesets; S01 (database) is stacked on step/s00-bootstrap.

## Step log
| Step | Branch | PR | Status | Notes |
|---|---|---|---|---|
| S00 | step/s00-bootstrap | [#1](https://github.com/2001Aswin89/relay-orchestrator/pull/1) | ready for review | Stack healthy; CI green; repo settings applied |
| S01 | step/s01-database | [#2](https://github.com/2001Aswin89/relay-orchestrator/pull/2) | ready for review | 5 tables via Alembic 0001; relay_test DB; 8 tests green |

## Decisions
- 2026-12-07: Plan v1 adopted (docs/PLAN.md).
- 2026-12-08: Plan v3 is the version in docs/PLAN.md. Repo created by Claude with Aswin's approval.
- 2026-12-08: Starter files copied from the starter commit's git blobs (LF), byte-identical to fe30f4a.

## Known issues
- GitGuardian flags the demo webhook secrets in the provided `data/seed_workflows.json` (unchangeable starter data). Needs Aswin's call: mark as false positive in GitGuardian, or add a `.gitguardian.yaml` ignore.

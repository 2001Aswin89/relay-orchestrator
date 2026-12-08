# API reference

Base URL `http://localhost:8080`. Examples below are real responses from the running stack
(some long fields shortened with `…`).

## Authentication

Every route except `GET /health`, `POST /hooks/{id}` and `/console` needs
`Authorization: Bearer <RELAY_API_TOKEN>` (demo: `relay-demo-token`). The token is compared
in constant time. Webhooks are authenticated by the workflow's own secret in `X-Relay-Secret`.

```json
401 {"error": {"message": "missing or invalid bearer token", "code": "unauthorized"}}
```

## Errors

Every error has the same shape; `details` lists all problems when there are several.

```json
{"error": {"message": "…", "code": "machine_readable_code", "details": [ … ]}}
```

| Status | Codes |
|---|---|
| 401 | `unauthorized`, `invalid_webhook_secret` |
| 404 | `not_found` |
| 409 | `workflow_exists`, `workflow_not_published`, `trigger_type_mismatch`, `run_already_terminal`, `approval_already_decided` |
| 422 | `invalid_request`, `invalid_shape`, and the publish problems below |

Publish problems: `invalid_shape`, `invalid_trigger`, `invalid_entry`, `invalid_limits`,
`duplicate_node_id`, `invalid_node_type`, `missing_required_param`, `invalid_param_value`,
`dangling_reference`. Publish warnings (published anyway): `unreachable_node`,
`approval_not_guaranteed`.

## Health

`GET /health`

```json
200 {"status": "ok", "worker_last_seen": "2026-12-08T09:02:11.489698+00:00"}
```

## Workflows

The definition shape is the starter pack's (`data/seed_workflows.json`): `id`, `name`,
`trigger` (`manual`, or `webhook` with `secret`), `entry`, `limits`, and `nodes[]` with
`next`, or `on_true`/`on_false` on condition nodes. Node types and parameters are in
`data/node_catalog.json`.

### `GET /workflows`

```json
200 {"workflows": [{"id": "wf_expense_approval", "name": "Expense approval", "description": "…",
  "status": "published", "version": 1, "trigger_type": "webhook", "has_unpublished_changes": false,
  "created_at": "…", "updated_at": "…", "published_at": "…"}, …]}
```

### `GET /workflows/{id}`

The summary plus `draft_definition` and `published_definition`. Webhook secrets are always
returned as `"secret": "***"`.

### `POST /workflows`

Body: a definition. Creates a draft (`version` 0). Structural problems return 422
`invalid_shape`; an existing id returns 409 `workflow_exists`.

```json
201 {"id": "wf_bad2", "status": "draft", "version": 0, "has_unpublished_changes": true, "draft_definition": {…}, "published_definition": null, …}
```

### `PUT /workflows/{id}`

Body: the full new definition (its `id` must match the path). Replaces the draft; the
published version and runs already started are untouched.

### `POST /workflows/{id}/publish`

Validates the draft and publishes it as the next version.

```json
422 {"error": {"message": "notify requires param 'to'", "code": "missing_required_param", "details": [
  {"code": "missing_required_param", "message": "notify requires param 'to'", "node_id": "a"},
  {"code": "missing_required_param", "message": "notify requires param 'message'", "node_id": "a"},
  {"code": "dangling_reference", "message": "'next' points to unknown node 'zz'", "node_id": "a"}]}}
```

On success: 200 with the workflow detail and `"warnings": [ … ]`.

## Triggers

Both only enqueue a run and return 202; the worker executes it.

### `POST /workflows/{id}/trigger`

Body `{"input": {...}}` (optional). Works for any published workflow.

```json
202 {"run_id": "run_bfc08852456b876a", "status": "queued"}
```

### `POST /hooks/{id}`

Header `X-Relay-Secret`, body = the event JSON (available as `trigger.body`). Checked in
this order: 404 unknown, 409 not published, 409 not a webhook workflow, 401 secret, 422 body.

```powershell
curl.exe -s -X POST http://localhost:8080/hooks/wf_expense_approval -H "X-Relay-Secret: whsec_expense_774" -H "Content-Type: application/json" -d '{\"employee_email\":\"dev@example.com\",\"amount_usd\":250,\"description\":\"Team dinner\"}'
```

```json
202 {"run_id": "run_bfc08852456b876a", "status": "queued"}
401 {"error": {"message": "missing or invalid X-Relay-Secret", "code": "invalid_webhook_secret"}}
```

## Runs

Statuses: `queued`, `running`, `waiting_approval`, `succeeded`, `failed`, `cancelled`.

### `GET /runs?workflow_id=&status=&limit=50`

Newest first, `limit` 1–500.

```json
200 {"runs": [{"id": "run_bfc08852456b876a", "run_id": "run_bfc08852456b876a",
  "workflow_id": "wf_expense_approval", "workflow_version": 1, "status": "succeeded",
  "trigger_type": "webhook", "current_node_id": "approved_notice", "steps_executed": 3,
  "ai_tokens_used": 0, "error": null, "created_at": "…", "started_at": "…", "finished_at": "…"}]}
```

### `GET /runs/{id}`

The summary plus `input`, `definition_snapshot` (secrets masked), `cancel_requested`,
`available_at` and `steps[]`:

```json
{
  "sequence": 3, "node_id": "approved_notice", "type": "notify", "status": "succeeded", "attempt": 1,
  "input": {"to": "dev@example.com", "channel": "email", "subject": "Expense approved",
            "message": "Your expense of $250 (Team dinner) was approved after review."},
  "output": {"delivered": true, "notification_id": "eml_5995701c80"},
  "error": null, "tokens": null, "ai_attempts": null,
  "idempotency_key": "run_bfc08852456b876a:approved_notice:3",
  "resume_at": null, "started_at": "…", "finished_at": "…", "duration_ms": 102, "approval_id": null
}
```

- `input` is the step's parameters after templates were filled in.
- AI steps add `tokens` (`prompt`, `completion`) and `ai_attempts` (each call, whether it
  was valid, and the validation error).
- Step `status` is `running`, `waiting`, `succeeded` or `failed`; `error` is
  `{code, message, retryable, details?}`.

A failed run carries the cause in `error`, for example
`{"code": "approval_required", "message": "'refund' requires an approved approval earlier in the run"}`,
`max_steps_exceeded`, `token_budget_exceeded`, `ai_output_invalid`, `template_unresolved`.

### `POST /runs/{id}/cancel`

Cancels a run that is queued, running or waiting for approval: 200 with the run detail.
A pending approval is cancelled with it; a step in progress is marked failed with code
`cancelled`. A finished run returns:

```json
409 {"error": {"message": "run 'run_bfc08852456b876a' is already succeeded", "code": "run_already_terminal"}}
```

## Approvals

### `GET /approvals?status=pending`

`status` is `pending`, `approved`, `rejected` or `cancelled` (omit for all).

```json
200 {"approvals": [{"id": "apr_6dce7cccd84e", "run_id": "run_bfc08852456b876a",
  "workflow_id": "wf_expense_approval", "node_id": "finance_gate", "step_sequence": 2,
  "message": "Expense of $250 from dev@example.com: Team dinner", "status": "pending",
  "decided_by": null, "decided_at": null, "created_at": "…"}]}
```

### `POST /approvals/{id}/approve` and `POST /approvals/{id}/reject`

Approve makes the run claimable again and it continues after the gate; reject ends the run
`cancelled`. Both return the approval (200). `decided_by` is `APPROVAL_DECIDER` from `.env`.

```json
200 {"id": "apr_6dce7cccd84e", "status": "approved", "decided_by": "demo-approver", "decided_at": "…", …}
```

## Side-effect calls

Every call that changes the outside world (`notify`, `order_action`, `http_request` with a
non-GET method) carries `Idempotency-Key: {run_id}:{node_id}:{sequence}`. The key is
created with the step row and reused by every retry and resume of that step.

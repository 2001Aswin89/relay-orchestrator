import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from relay.models import Approval, Run, Step
from relay.seed import seed

ROOT = Path(__file__).resolve().parents[2]
SEEDS = {
    w["id"]: w
    for w in json.loads((ROOT / "data" / "seed_workflows.json").read_text(encoding="utf-8"))[
        "workflows"
    ]
}
EXPENSE_SECRET = SEEDS["wf_expense_approval"]["trigger"]["secret"]
SMALL = {"employee_email": "dev@example.com", "amount_usd": 40, "description": "Lunch"}


@pytest.fixture(autouse=True)
def seeded(db):
    with db() as s:
        seed(s)
        s.commit()


def hook(client, body=SMALL, secret=EXPENSE_SECRET, wid="wf_expense_approval", **kw):
    headers = {"Authorization": ""}
    if secret is not None:
        headers["X-Relay-Secret"] = secret
    if "content" in kw:
        return client.post(f"/hooks/{wid}", content=kw["content"], headers=headers)
    return client.post(f"/hooks/{wid}", json=body, headers=headers)


def test_webhook_with_right_secret_queues_run_with_snapshot(client, db):
    r = hook(client)
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "queued" and body["run_id"].startswith("run_")
    assert len(body["run_id"]) == len("run_") + 16
    with db() as s:
        run = s.get(Run, body["run_id"])
        assert run.definition_snapshot == SEEDS["wf_expense_approval"]
        assert run.input == SMALL
        assert run.trigger_type == "webhook"
        assert run.workflow_version == 1


@pytest.mark.parametrize("secret", [None, "", "wrong-secret", EXPENSE_SECRET + "x"])
def test_webhook_wrong_or_missing_secret_401(client, secret):
    r = hook(client, secret=secret)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_webhook_secret"
    assert "whsec_" not in r.text


def test_webhook_needs_no_bearer_token(client):
    assert hook(client).status_code == 202


@pytest.mark.parametrize("content", [b"[1,2]", b'"text"', b"42", b"not json", b""])
def test_webhook_non_object_body_422(client, content):
    r = hook(client, content=content)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_request"


def test_webhook_on_manual_workflow_409(client):
    r = hook(client, wid="wf_runaway", secret="anything")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "trigger_type_mismatch"


def test_webhook_unknown_workflow_404(client):
    assert hook(client, wid="wf_nope").status_code == 404


def test_unpublished_workflow_409_for_both_triggers(client):
    draft = dict(SEEDS["wf_expense_approval"], id="wf_draft_only")
    assert client.post("/workflows", json=draft).status_code == 201
    r = client.post("/workflows/wf_draft_only/trigger", json={"input": {}})
    assert r.status_code == 409 and r.json()["error"]["code"] == "workflow_not_published"
    r = hook(client, wid="wf_draft_only")
    assert r.status_code == 409 and r.json()["error"]["code"] == "workflow_not_published"


def test_manual_trigger_input_and_defaults(client, db):
    r = client.post("/workflows/wf_slow_fulfillment/trigger", json={"input": {"order_id": "o1"}})
    assert r.status_code == 202
    r2 = client.post("/workflows/wf_runaway/trigger")
    assert r2.status_code == 202
    r3 = client.post("/workflows/wf_runaway/trigger", json={})
    with db() as s:
        assert s.get(Run, r.json()["run_id"]).input == {"order_id": "o1"}
        assert s.get(Run, r2.json()["run_id"]).input == {}
        assert s.get(Run, r3.json()["run_id"]).trigger_type == "manual"


def test_manual_trigger_allowed_on_webhook_workflow(client):
    r = client.post("/workflows/wf_expense_approval/trigger", json={"input": SMALL})
    assert r.status_code == 202


@pytest.mark.parametrize("payload", [{"input": [1]}, {"input": "x"}, [1]])
def test_manual_trigger_bad_input_422(client, payload):
    r = client.post("/workflows/wf_runaway/trigger", json=payload)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_manual_trigger_needs_token(client):
    r = client.post("/workflows/wf_runaway/trigger", headers={"Authorization": ""})
    assert r.status_code == 401


def test_republish_does_not_change_existing_snapshot(client, db):
    run_id = client.post("/workflows/wf_runaway/trigger").json()["run_id"]
    edited = json.loads(json.dumps(SEEDS["wf_runaway"]))
    edited["limits"]["max_steps"] = 3
    client.put("/workflows/wf_runaway", json=edited)
    client.post("/workflows/wf_runaway/publish")
    new_run = client.post("/workflows/wf_runaway/trigger").json()["run_id"]
    with db() as s:
        assert s.get(Run, run_id).definition_snapshot["limits"]["max_steps"] == 12
        assert s.get(Run, new_run).definition_snapshot["limits"]["max_steps"] == 3
        assert s.get(Run, new_run).workflow_version == 2


def test_get_run_returns_trace_shape_and_masks_secrets(client, db):
    payload = dict(SMALL, description=f"leak {EXPENSE_SECRET}")
    run_id = hook(client, body=payload).json()["run_id"]
    now = datetime.now(UTC)
    with db() as s:
        s.add(
            Step(
                run_id=run_id,
                sequence=1,
                node_id="finance_gate",
                node_type="approval",
                status="waiting",
                attempt=1,
                resolved_input={"message": f"secret is {EXPENSE_SECRET}"},
                started_at=now,
            )
        )
        s.commit()
        s.add(
            Approval(
                id="apr_000000000001",
                run_id=run_id,
                node_id="finance_gate",
                step_sequence=1,
                message="m",
            )
        )
        s.commit()
    r = client.get(f"/runs/{run_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "queued" and body["id"] == run_id
    assert body["definition_snapshot"]["trigger"]["secret"] == "***"
    step = body["steps"][0]
    assert {
        "sequence",
        "node_id",
        "type",
        "status",
        "attempt",
        "input",
        "output",
        "error",
        "tokens",
        "idempotency_key",
        "started_at",
        "duration_ms",
        "approval_id",
    } <= set(step)
    assert step["approval_id"] == "apr_000000000001"
    assert step["input"]["message"] == "secret is ***"
    assert "whsec_" not in r.text


def test_get_unknown_run_404(client):
    r = client.get("/runs/run_nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_list_runs_filters_and_order(client, db):
    a = client.post("/workflows/wf_runaway/trigger").json()["run_id"]
    b = hook(client).json()["run_id"]
    c = client.post("/workflows/wf_runaway/trigger").json()["run_id"]
    with db() as s:
        base = datetime.now(UTC)
        for i, rid in enumerate([a, b, c]):
            s.get(Run, rid).created_at = base + timedelta(seconds=i)
        s.get(Run, c).status = "failed"
        s.commit()
    runs = client.get("/runs").json()["runs"]
    assert [r["id"] for r in runs] == [c, b, a]
    assert [r["id"] for r in client.get("/runs?workflow_id=wf_runaway").json()["runs"]] == [c, a]
    assert [r["id"] for r in client.get("/runs?status=failed").json()["runs"]] == [c]
    assert len(client.get("/runs?limit=1").json()["runs"]) == 1
    assert client.get("/runs?status=paused").status_code == 422

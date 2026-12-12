import copy
import json
from pathlib import Path

import pytest

from relay.seed import load_definitions, seed

ROOT = Path(__file__).resolve().parents[2]
SEEDS = json.loads((ROOT / "data" / "seed_workflows.json").read_text(encoding="utf-8"))["workflows"]
LIMITS = {"max_steps": 5, "timeout_seconds": 60, "max_ai_tokens": 0}


def definition(wid="wf_hello", **overrides):
    d = {
        "id": wid,
        "name": "Hello",
        "trigger": {"type": "webhook", "secret": "whsec_test_123"},
        "entry": "hello",
        "limits": dict(LIMITS),
        "nodes": [
            {
                "id": "hello",
                "type": "notify",
                "params": {"channel": "chat", "to": "#test", "message": "hi"},
                "next": None,
            }
        ],
    }
    d.update(overrides)
    return d


@pytest.fixture
def seeded(db):
    with db() as s:
        seed(s)
        s.commit()


def test_health_needs_no_token(client):
    r = client.get("/health", headers={"Authorization": ""})
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "worker_last_seen": None}


@pytest.mark.parametrize("header", ["", "Bearer wrong", "Basic relay-demo-token", "Bearer"])
def test_platform_routes_need_bearer_token(client, header):
    r = client.get("/workflows", headers={"Authorization": header})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


def test_seeded_workflows_listed_as_published(client, seeded):
    r = client.get("/workflows")
    assert r.status_code == 200
    rows = {w["id"]: w for w in r.json()["workflows"]}
    assert set(rows) == {s["id"] for s in SEEDS} | {"wf_schema_demo"}
    for row in rows.values():
        assert row["status"] == "published"
        assert row["version"] == 1
        assert row["has_unpublished_changes"] is False
    assert rows["wf_expense_approval"]["trigger_type"] == "webhook"
    assert rows["wf_runaway"]["trigger_type"] == "manual"


def test_seeding_twice_does_not_duplicate(db):
    with db() as s:
        first = seed(s)
        s.commit()
        second = seed(s)
        s.commit()
    assert sorted(first) == sorted(d["id"] for d in load_definitions())
    assert second == []


def test_create_publish_list(client):
    r = client.post("/workflows", json=definition())
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "draft" and body["version"] == 0
    assert body["published_definition"] is None

    r = client.post("/workflows/wf_hello/publish")
    assert r.status_code == 200
    assert r.json()["version"] == 1 and r.json()["warnings"] == []

    rows = {w["id"]: w for w in client.get("/workflows").json()["workflows"]}
    assert rows["wf_hello"]["status"] == "published"


@pytest.mark.parametrize(
    ("node", "code"),
    [
        ({"id": "n1", "type": "teleport", "params": {}, "next": None}, "invalid_node_type"),
        (
            {"id": "n1", "type": "notify", "params": {"channel": "chat"}, "next": None},
            "missing_required_param",
        ),
        (
            {"id": "n1", "type": "delay", "params": {"seconds": 1}, "next": "ghost"},
            "dangling_reference",
        ),
    ],
)
def test_bad_definitions_rejected_at_publish(client, node, code):
    bad = definition("wf_bad", trigger={"type": "manual"}, entry="n1", nodes=[node])
    assert client.post("/workflows", json=bad).status_code == 201
    r = client.post("/workflows/wf_bad/publish")
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["code"] == code
    assert error["message"]
    assert all(d["code"] == code for d in error["details"])
    assert client.get("/workflows/wf_bad").json()["status"] == "draft"


def test_publish_returns_warnings(client):
    nodes = [
        {
            "id": "refund",
            "type": "order_action",
            "params": {"action": "refund", "order_id": "ord_2002"},
            "next": None,
        }
    ]
    client.post("/workflows", json=definition(entry="refund", nodes=nodes))
    r = client.post("/workflows/wf_hello/publish")
    assert r.status_code == 200
    assert [w["code"] for w in r.json()["warnings"]] == ["approval_not_guaranteed"]


def test_duplicate_id_conflicts(client):
    client.post("/workflows", json=definition())
    r = client.post("/workflows", json=definition())
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "workflow_exists"


def test_structural_problems_rejected_at_create(client):
    r = client.post("/workflows", json={"id": "wf_x", "name": "x"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_shape"
    assert len(r.json()["error"]["details"]) == 4


@pytest.mark.parametrize("payload", ["[1, 2]", "not json", '"text"'])
def test_non_object_body_is_invalid_request(client, payload):
    r = client.post("/workflows", content=payload, headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_request"


def test_unknown_workflow_and_route_404(client):
    assert client.get("/workflows/nope").json()["error"]["code"] == "not_found"
    assert client.post("/workflows/nope/publish").status_code == 404
    r = client.get("/no/such/route")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_edit_after_publish_keeps_published_until_republish(client):
    client.post("/workflows", json=definition())
    client.post("/workflows/wf_hello/publish")

    edited = definition(name="Hello v2")
    edited["nodes"][0]["params"]["message"] = "changed"
    r = client.put("/workflows/wf_hello", json=edited)
    assert r.status_code == 200
    body = r.json()
    assert body["has_unpublished_changes"] is True
    assert body["version"] == 1
    assert body["published_definition"]["nodes"][0]["params"]["message"] == "hi"
    assert body["draft_definition"]["nodes"][0]["params"]["message"] == "changed"

    r = client.post("/workflows/wf_hello/publish")
    assert r.json()["version"] == 2
    assert r.json()["published_definition"]["nodes"][0]["params"]["message"] == "changed"
    assert r.json()["has_unpublished_changes"] is False


def test_invalid_edit_does_not_touch_published(client):
    client.post("/workflows", json=definition())
    client.post("/workflows/wf_hello/publish")
    broken = definition(entry="ghost")
    assert client.put("/workflows/wf_hello", json=broken).status_code == 200
    assert client.post("/workflows/wf_hello/publish").status_code == 422
    body = client.get("/workflows/wf_hello").json()
    assert body["version"] == 1 and body["published_definition"]["entry"] == "hello"


def test_put_id_mismatch_rejected(client):
    client.post("/workflows", json=definition())
    r = client.put("/workflows/wf_hello", json=definition("wf_other"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_secrets_masked_everywhere(client, seeded):
    client.post("/workflows", json=definition())
    responses = [
        client.get("/workflows"),
        client.get("/workflows/wf_hello"),
        client.get("/workflows/wf_expense_approval"),
        client.post("/workflows/wf_hello/publish"),
        client.put("/workflows/wf_hello", json=definition()),
        client.post("/workflows", json=definition()),  # 409 error body
        client.put("/workflows/wf_hello", json=definition(entry=None)),
    ]
    for r in responses:
        assert "whsec_" not in r.text, r.request.url
    detail = client.get("/workflows/wf_expense_approval").json()
    assert detail["published_definition"]["trigger"]["secret"] == "***"
    assert detail["draft_definition"]["trigger"]["secret"] == "***"


def test_masking_does_not_change_stored_definition(client, db):
    client.post("/workflows", json=definition())
    from relay.models import Workflow

    with db() as s:
        stored = s.get(Workflow, "wf_hello").draft_definition
    assert stored["trigger"]["secret"] == "whsec_test_123"


def test_seed_definition_unchanged_by_load():
    assert copy.deepcopy(load_definitions()[: len(SEEDS)]) == SEEDS

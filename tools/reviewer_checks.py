#!/usr/bin/env python3
"""Reviewer checks that the smoke test does not cover.

    docker compose --profile tools run --rm tools python tools/reviewer_checks.py

1. double_webhook   the same webhook body twice gives two runs; each run's
                    idempotency keys appear exactly once as executed in the
                    mock world ledger (checked per key, not with
                    duplication_check, which would flag identical payloads)
2. republish_paused a run paused at an approval finishes on the definition it
                    started with, even after a new version is published
3. secret_search    no webhook secret (whsec_) and no AI key in GET /workflows,
                    a workflow detail, a run trace or error bodies
4. gate_bypass      a refund reachable without an approval publishes with a
                    warning, and the engine refuses it at run time with no
                    order action in the ledger
5. restart          three queued runs survive a restart (tools/restart_check.py)
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = os.environ.get("RELAY_BASE", "http://api:8080")
WORLD = os.environ.get("MOCK_WORLD", "http://mockworld:9210")
TOKEN = os.environ.get("RELAY_API_TOKEN", "relay-demo-token")
TERMINAL = {"succeeded", "failed", "cancelled", "waiting_approval"}


def request(method, url, body=None, headers=None, auth=True):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if auth:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode()


def call(method, path, body=None, **kw):
    status, text = request(method, API + path, body, **kw)
    if status >= 400:
        raise RuntimeError(f"{method} {path} -> {status} {text}")
    return json.loads(text or "{}")


def ledger():
    return json.loads(request("GET", f"{WORLD}/admin/ledger", auth=False)[1])["entries"]


def wait(run_id, done=TERMINAL, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        run = call("GET", f"/runs/{run_id}")
        if run["status"] in done:
            return run
        time.sleep(0.5)
    raise TimeoutError(f"run {run_id} did not settle")


def seed_secret(workflow_id):
    data = json.loads((ROOT / "data" / "seed_workflows.json").read_text(encoding="utf-8"))
    return next(w for w in data["workflows"] if w["id"] == workflow_id)["trigger"]["secret"]


def check_double_webhook(ctx):
    body = {
        "employee_email": "twice@example.com",
        "amount_usd": 20,
        "description": f"double webhook {uuid.uuid4().hex[:8]}",
    }
    headers = {"X-Relay-Secret": seed_secret("wf_expense_approval")}
    ids = [
        call("POST", "/hooks/wf_expense_approval", body, headers=headers, auth=False)["run_id"]
        for _ in range(2)
    ]
    runs = [wait(r) for r in ids]
    ctx["trace_run"] = runs[0]
    entries = ledger()
    problems = []
    if ids[0] == ids[1]:
        problems.append("both webhooks returned the same run")
    keys = []
    for run in runs:
        if run["status"] != "succeeded":
            problems.append(f"{run['id']} ended {run['status']}")
        for step in run["steps"]:
            if step["node_id"] != "auto_ok":
                continue
            key = step["idempotency_key"]
            keys.append(key)
            executed = [e for e in entries if e["idempotency_key"] == key and not e["replayed"]]
            if len(executed) != 1:
                problems.append(f"key {key} executed {len(executed)} times")
    if len(set(keys)) != 2:
        problems.append(f"expected two distinct side-effect keys, got {keys}")
    return not problems, f"runs {ids}, keys {keys}" if not problems else "; ".join(problems)


def check_republish_paused(ctx):
    wid = f"rc_republish_{uuid.uuid4().hex[:6]}"

    def definition(tag):
        return {
            "id": wid,
            "name": "Republish while paused",
            "trigger": {"type": "manual"},
            "entry": "gate",
            "limits": {"max_steps": 10},
            "nodes": [
                {"id": "gate", "type": "approval", "params": {"message": "ok?"}, "next": "tell"},
                {
                    "id": "tell",
                    "type": "notify",
                    "params": {"channel": "chat", "to": "#ops", "message": f"version {tag}"},
                    "next": None,
                },
            ],
        }

    call("POST", "/workflows", definition("one"))
    call("POST", f"/workflows/{wid}/publish")
    run_id = call("POST", f"/workflows/{wid}/trigger", {"input": {}})["run_id"]
    run = wait(run_id)
    if run["status"] != "waiting_approval":
        return False, f"run did not pause ({run['status']})"
    call("PUT", f"/workflows/{wid}", definition("two"))
    call("POST", f"/workflows/{wid}/publish")
    [apr] = [
        a for a in call("GET", "/approvals?status=pending")["approvals"] if a["run_id"] == run_id
    ]
    call("POST", f"/approvals/{apr['id']}/approve")
    run = wait(run_id, {"succeeded", "failed", "cancelled"})
    sent = [
        e["payload"].get("message")
        for e in ledger()
        if e["idempotency_key"] and e["idempotency_key"].startswith(run_id)
    ]
    ok = run["status"] == "succeeded" and sent == ["version one"]
    return ok, f"run {run['status']}, sent {sent} (published version is now 'two')"


def check_secret_search(ctx):
    texts = {
        "GET /workflows": request("GET", f"{API}/workflows")[1],
        "GET /workflows/wf_support_triage": request("GET", f"{API}/workflows/wf_support_triage")[1],
        "run trace": json.dumps(ctx.get("trace_run") or {}),
        "bad webhook secret": request(
            "POST",
            f"{API}/hooks/wf_expense_approval",
            {"x": 1},
            headers={"X-Relay-Secret": "wrong"},
            auth=False,
        )[1],
        "missing token": request("GET", f"{API}/workflows", auth=False)[1],
        "failed run": json.dumps(ctx.get("failed_run") or {}),
    }
    needles = ["whsec_"]
    ai_key = os.environ.get("AI_API_KEY", "")
    if len(ai_key) >= 8:
        needles.append(ai_key)
    leaks = [
        f"{where} contains a secret" for where, text in texts.items() for n in needles if n in text
    ]
    note = f"searched {len(texts)} bodies for whsec_" + (
        " and the AI key" if len(needles) > 1 else " (no AI key set, key search skipped)"
    )
    return not leaks, "; ".join(leaks) or note


def check_gate_bypass(ctx):
    wid = f"rc_bypass_{uuid.uuid4().hex[:6]}"
    definition = {
        "id": wid,
        "name": "Gate bypass attempt",
        "trigger": {"type": "manual"},
        "entry": "shortcut",
        "limits": {"max_steps": 10},
        "nodes": [
            {
                "id": "shortcut",
                "type": "condition",
                "params": {"left": "{{trigger.body.skip}}", "op": "equals", "right": "yes"},
                "on_true": "refund",
                "on_false": "gate",
            },
            {"id": "gate", "type": "approval", "params": {"message": "refund?"}, "next": "refund"},
            {
                "id": "refund",
                "type": "order_action",
                "params": {"action": "refund", "order_id": "ord_1001"},
                "next": None,
            },
        ],
    }
    call("POST", "/workflows", definition)
    published = call("POST", f"/workflows/{wid}/publish")
    warned = any(w["code"] == "approval_not_guaranteed" for w in published.get("warnings", []))
    run_id = call("POST", f"/workflows/{wid}/trigger", {"input": {"skip": "yes"}})["run_id"]
    run = wait(run_id, {"succeeded", "failed", "cancelled"})
    ctx["failed_run"] = run
    refunds = [
        e
        for e in ledger()
        if e["action"].startswith("order.") and (e["idempotency_key"] or "").startswith(run_id)
    ]
    code = (run.get("error") or {}).get("code")
    ok = warned and run["status"] == "failed" and code == "approval_required" and not refunds
    return (
        ok,
        f"publish warning={warned}, run {run['status']} ({code}), order actions {len(refunds)}",
    )


def check_restart(ctx):
    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "restart_check.py")], capture_output=True, text=True
    )
    last = (proc.stdout.strip().splitlines() or ["no output"])[-1]
    return proc.returncode == 0, last


CHECKS = [
    ("double_webhook", check_double_webhook),
    ("republish_paused", check_republish_paused),
    ("gate_bypass", check_gate_bypass),
    ("secret_search", check_secret_search),
    ("restart", check_restart),
]


def main():
    request("POST", f"{WORLD}/admin/reset", auth=False)
    ctx, results = {}, []
    for name, fn in CHECKS:
        try:
            ok, detail = fn(ctx)
        except Exception as exc:  # report and continue with the next check
            ok, detail = False, f"error: {exc}"
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name:17} {detail}")
    passed = sum(results)
    print(f"SUMMARY reviewer_checks passed={passed} failed={len(results) - passed}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())

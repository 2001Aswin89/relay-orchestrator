#!/usr/bin/env python3
"""Failure drills (R7, P6), run locally in the `tools` container and recorded in
docs/VERIFICATION.md (not in CI):

    docker compose run --rm tools python tools/failure_drills.py            # a and b
    docker compose run --rm tools python tools/failure_drills.py a b c

  a  mock world down, restored after 6 s; the run succeeds after several attempts.
  b  fail_rate 0.3 across 10 runs, each with a unique payload; all succeed and
     duplication_check exits 0.
  c  latency 15 s > HTTP timeout; the step is retried with the same key and the
     late first call is absorbed as a replay.

Uses wf_expense_approval with small amounts (condition -> one email).
"""

import json
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API, WORLD, TOKEN = "http://api:8080", "http://mockworld:9210", "relay-demo-token"
SEEDS = json.loads((ROOT / "data" / "seed_workflows.json").read_text(encoding="utf-8"))
SECRET = next(w for w in SEEDS["workflows"] if w["id"] == "wf_expense_approval")["trigger"][
    "secret"
]


def call(method, url, body=None, headers=None, timeout=10):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        return json.loads(raw) if raw.strip() else {}


def world_config(**cfg):
    call("POST", f"{WORLD}/admin/config", cfg)


def trigger_expense(tag):
    body = {
        "employee_email": f"drill-{tag}@example.com",
        "amount_usd": 12,
        "description": f"drill {tag} {uuid.uuid4().hex[:8]}",
    }
    return call("POST", f"{API}/hooks/wf_expense_approval", body, {"X-Relay-Secret": SECRET})[
        "run_id"
    ]


def get_run(run_id):
    return call("GET", f"{API}/runs/{run_id}", headers={"Authorization": f"Bearer {TOKEN}"})


def wait_done(run_id, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        run = get_run(run_id)
        if run["status"] in ("succeeded", "failed", "cancelled"):
            return run
        time.sleep(0.5)
    raise TimeoutError(f"run {run_id} did not finish in {timeout}s")


def notify_step(run):
    return next(s for s in run["steps"] if s["type"] == "notify")


def ledger():
    return call("GET", f"{WORLD}/admin/ledger")["entries"]


def dup_check():
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "duplication_check.py"), "--url", WORLD]
    ).returncode


def reset():
    call("POST", f"{WORLD}/admin/reset", {})
    world_config(mode="ok", fail_rate=0, latency_ms=0)


def drill_a():
    print("\n[a] mock world down, restored after 6 s")
    reset()
    world_config(mode="down")
    run_id = trigger_expense("a")
    time.sleep(6)
    world_config(mode="ok")
    print("    mock world restored")
    run = wait_done(run_id)
    step = notify_step(run)
    print(f"    run {run_id}: {run['status']}, notify attempts={step['attempt']}")
    ok = run["status"] == "succeeded" and step["attempt"] > 1 and dup_check() == 0
    return ok, f"status={run['status']} attempts={step['attempt']}"


def drill_b(n=10):
    print(f"\n[b] fail_rate 0.3 across {n} runs (unique payloads)")
    reset()
    world_config(fail_rate=0.3)
    run_ids = [trigger_expense(f"b{i}") for i in range(n)]
    runs = [wait_done(r, timeout=120) for r in run_ids]
    world_config(fail_rate=0)
    attempts = [notify_step(r)["attempt"] for r in runs]
    statuses = [r["status"] for r in runs]
    print(f"    statuses={statuses}")
    print(f"    notify attempts per run={attempts} (injected 500s are not in the ledger)")
    code = dup_check()
    ok = all(s == "succeeded" for s in statuses) and code == 0
    return (
        ok,
        f"succeeded={statuses.count('succeeded')}/{n} retries={sum(attempts) - n} dup_exit={code}",
    )


def drill_c(latency_ms=15000):
    print(f"\n[c] latency {latency_ms} ms > HTTP timeout; retried with the same key")
    reset()
    world_config(latency_ms=latency_ms)
    started = time.monotonic()
    run_id = trigger_expense("c")
    # Keep the latency until the first (timed-out) call has finished inside the
    # mock world, so every later attempt meets its stored key.
    time.sleep(latency_ms / 1000 + 1.5)
    world_config(latency_ms=0)
    print(f"    latency restored after {time.monotonic() - started:.1f}s")
    run = wait_done(run_id, timeout=120)
    step = notify_step(run)
    entries = [e for e in ledger() if e["action"] == "email.send"]
    executed = [e for e in entries if not e["replayed"] and 200 <= e["status"] < 300]
    replays = [e for e in entries if e["replayed"]]
    keys = {e["idempotency_key"] for e in entries}
    print(
        f"    run {run_id}: {run['status']}, attempts={step['attempt']},"
        f" executed={len(executed)}, replays={len(replays)}, keys={len(keys)}"
    )
    ok = (
        run["status"] == "succeeded"
        and len(executed) == 1
        and len(replays) >= 1
        and keys == {step["idempotency_key"]}
    )
    return ok, f"attempts={step['attempt']} executed={len(executed)} replays={len(replays)}"


def main():
    chosen = sys.argv[1:] or ["a", "b"]
    drills = {"a": drill_a, "b": drill_b, "c": drill_c}
    results = {}
    try:
        for name in chosen:
            results[name] = drills[name]()
    finally:
        world_config(mode="ok", fail_rate=0, latency_ms=0)
    print("\nSUMMARY")
    for name, (ok, detail) in results.items():
        print(f"  drill {name}: {'PASS' if ok else 'FAIL'}  {detail}")
    return 0 if all(ok for ok, _ in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Reviewer check: several queued runs survive a full restart and all complete.

    docker compose run --rm tools python tools/restart_check.py

Stops the worker, queues three runs (unique payloads), restarts api and worker
with `docker compose restart`, then waits until all three succeed.
"""

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API, TOKEN = "http://api:8080", "relay-demo-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def call(method, path, body=None, timeout=10):
    req = urllib.request.Request(
        API + path, data=json.dumps(body).encode() if body is not None else None, method=method
    )
    req.add_header("Content-Type", "application/json")
    for k, v in AUTH.items():
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read() or b"{}")


def compose(*args):
    print(f"  $ docker compose {' '.join(args)}")
    subprocess.run(["docker", "compose", *args], check=True, cwd=ROOT, stdout=subprocess.DEVNULL)


def main():
    compose("stop", "worker")
    run_ids = []
    for i in range(3):
        body = {
            "employee_email": f"restart{i}@example.com",
            "amount_usd": 10 + i,
            "description": f"restart check {uuid.uuid4().hex[:8]}",
        }
        run_ids.append(
            call("POST", "/workflows/wf_expense_approval/trigger", {"input": body})["run_id"]
        )
    statuses = [call("GET", f"/runs/{r}")["status"] for r in run_ids]
    print(f"queued before restart: {statuses}")
    compose("restart", "api", "worker")

    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            statuses = [call("GET", f"/runs/{r}")["status"] for r in run_ids]
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(1)  # api still restarting
            continue
        if all(s in ("succeeded", "failed", "cancelled") for s in statuses):
            break
        time.sleep(1)
    ok = statuses == ["succeeded"] * 3
    print(f"after restart: {dict(zip(run_ids, statuses, strict=True))}")
    print(f"SUMMARY restart_check result={'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

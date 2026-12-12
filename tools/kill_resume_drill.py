#!/usr/bin/env python3
"""Kill-and-resume drill (R6). Stdlib only; runs in the `tools` container:

    docker compose run --rm tools python tools/kill_resume_drill.py
    docker compose run --rm tools python tools/kill_resume_drill.py --kill-point inflight

Steps: reset the mock world, trigger wf_slow_fulfillment with the pay_201 body,
wait for the confirmation email in the ledger, SIGKILL the worker, wait, start
it again, wait for the run to succeed, then run scripts/duplication_check.py and
exit with its code.

Kill points:
  delay     (default) kill during the 20 s durable delay.
  inflight  set mock world latency to 5 s, kill while create_shipment is in flight,
            restore latency, restart; expects at least one replay absorbed.
"""

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def call(method, url, body=None, token=None, timeout=10):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        return json.loads(raw) if raw.strip() else {}


def compose(*args):
    cmd = ["docker", "compose", *args]
    print(f"  $ {' '.join(cmd)}")
    subprocess.run(cmd, check=True, cwd=ROOT, stdout=subprocess.DEVNULL)


def wait_for(predicate, timeout, interval=0.25, what="condition"):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise TimeoutError(f"timed out after {timeout}s waiting for {what}")


def payload(pid):
    for line in (ROOT / "data" / "sample_payloads.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if row["id"] == pid:
                return row["body"]
    raise KeyError(pid)


def stamp():
    return datetime.now(UTC).strftime("%H:%M:%S.%f")[:-3]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://api:8080")
    ap.add_argument("--world", default="http://mockworld:9210")
    ap.add_argument("--token", default="relay-demo-token")
    ap.add_argument("--kill-point", choices=["delay", "inflight"], default="delay")
    ap.add_argument("--latency-ms", type=int, default=5000)
    ap.add_argument("--timeout", type=float, default=120)
    args = ap.parse_args()

    def ledger():
        return call("GET", f"{args.world}/admin/ledger")["entries"]

    def run():
        return call("GET", f"{args.url}/runs/{run_id}", token=args.token)

    print(f"[{stamp()}] reset mock world")
    call("POST", f"{args.world}/admin/reset", {})
    call("POST", f"{args.world}/admin/config", {"mode": "ok", "fail_rate": 0, "latency_ms": 0})

    body = payload("pay_201")
    run_id = call(
        "POST", f"{args.url}/workflows/wf_slow_fulfillment/trigger", {"input": body}, args.token
    )["run_id"]
    print(f"[{stamp()}] triggered wf_slow_fulfillment run {run_id}")

    wait_for(
        lambda: any(e["action"] == "email.send" for e in ledger()), 30, what="confirmation email"
    )
    print(f"[{stamp()}] confirmation email in ledger")

    wait_after_kill = 3.0
    if args.kill_point == "inflight":
        call("POST", f"{args.world}/admin/config", {"latency_ms": args.latency_ms})
        print(f"[{stamp()}] mock world latency {args.latency_ms} ms; waiting for create_shipment")

        def shipment_in_flight():
            steps = run().get("steps", [])
            return any(
                s["node_id"] == "create_shipment" and s["status"] == "running" and s["attempt"] >= 1
                for s in steps
            )

        wait_for(shipment_in_flight, 60, what="create_shipment in flight")
        time.sleep(0.5)  # the request is now waiting inside the mock world
        # The killed request still completes inside the mock world; restart only after
        # it has finished so the resumed call meets the stored key.
        wait_after_kill = args.latency_ms / 1000 + 2

    killed_at = stamp()
    print(f"[{killed_at}] KILL worker (SIGKILL) at kill point '{args.kill_point}'")
    compose("kill", "-s", "SIGKILL", "worker")
    if args.kill_point == "inflight":
        call("POST", f"{args.world}/admin/config", {"latency_ms": 0})
    time.sleep(wait_after_kill)
    print(f"[{stamp()}] start worker")
    compose("start", "worker")

    final = wait_for(
        lambda: (r := run())["status"] in ("succeeded", "failed", "cancelled") and r,
        args.timeout,
        interval=0.5,
        what="run to finish",
    )
    print(f"[{stamp()}] run {run_id} finished: {final['status']}")
    for s in final["steps"]:
        print(
            f"    {s['sequence']:>2} {s['node_id']:<16} {s['status']:<10} attempt={s['attempt']}"
            f" key={s['idempotency_key']}"
        )

    entries = ledger()
    executed = [e for e in entries if not e["replayed"] and 200 <= e["status"] < 300]
    replays = [e for e in entries if e["replayed"]]
    print(f"ledger: {len(executed)} executed, {len(replays)} replays absorbed")

    print("duplication_check:")
    check = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "duplication_check.py"), "--url", args.world]
    )

    ok = final["status"] == "succeeded" and check.returncode == 0 and len(executed) == 3
    if args.kill_point == "inflight" and not replays:
        print("FAIL: expected at least one replay absorbed for the in-flight kill")
        ok = False
    print(
        f"SUMMARY kill_point={args.kill_point} killed_at={killed_at} run={run_id} "
        f"status={final['status']} executed={len(executed)} replays={len(replays)} "
        f"duplication_check_exit={check.returncode} result={'PASS' if ok else 'FAIL'}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (TimeoutError, urllib.error.URLError, subprocess.CalledProcessError) as exc:
        print(f"DRILL ERROR: {exc}")
        sys.exit(2)

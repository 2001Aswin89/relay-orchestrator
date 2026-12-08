# Verification report

Draft, filled in step by step; finalised in S13/S15 with the release commit.
All commands run in containers on Windows 11 + Docker Desktop.

## Kill-and-resume drill (R6) — S06

`docker compose run --rm tools python tools/kill_resume_drill.py [--kill-point inflight]`

| Date (UTC) | Kill point | Run | Result | Executed | Replays | duplication_check |
|---|---|---|---|---|---|---|
| 2026-12-08 07:59 | delay | run_2a6479eeb0ebe946 | succeeded | 3 | 0 | exit 0 |
| 2026-12-08 08:00 | delay | run_17cedc463dc47eab | succeeded | 3 | 0 | exit 0 |
| 2026-12-08 08:00 | delay | run_a271ab19616542f2 | succeeded | 3 | 0 | exit 0 |
| 2026-12-08 08:00 | inflight (latency 5 s) | run_31b6c45d49864820 | succeeded | 3 | 1 | exit 0 |

In the in-flight case `create_shipment` shows `attempt=2` with the same key
`run_…:create_shipment:3`; the mock world absorbed the resumed call as a replay.

## Failure drills (R7, P6) — S07

`docker compose run --rm tools python tools/failure_drills.py a b c`

| Date (UTC) | Drill | Result | Detail |
|---|---|---|---|
| 2026-12-08 | (a) mock world down, restored after 6 s | PASS | run succeeded; notify attempts = 3 (503, 503, 200) |
| 2026-12-08 | (b) fail_rate 0.3, 10 runs, unique payloads | PASS | 10/10 succeeded; 2 retries; duplication_check exit 0, 10 emails executed once |
| 2026-12-08 | (c) latency 15 s > 10 s timeout | PASS | attempts = 3, one key, 1 executed, 1 replay absorbed |

Retry policy: 5 attempts, backoff `min(30, 2 × 2^(attempt-1))` s plus up to 20 % jitter,
scheduled through the queue (`runs.available_at`), worker released between attempts.
4xx responses fail the step immediately.

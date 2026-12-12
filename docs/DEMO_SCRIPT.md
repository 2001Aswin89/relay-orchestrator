# Demo script (under 5 minutes)

Everything shown here was verified in `docs/VERIFICATION.md`. Use the live model
(`AI_PROVIDER=openai_compatible` in `.env`, `gemini-3.5-flash-lite`) for the AI parts; with
the `fake` provider every triage ticket is labelled the same way.

## Before recording

```powershell
docker compose up -d --build --wait api worker mockworld
```

```powershell
Invoke-RestMethod -Method Post http://localhost:9210/admin/reset
```

Reset the mock world right before recording: `pay_002` and `pay_inject_001` both use order
`ord_2002`, and a second refund of the same order returns 409.

Open three windows side by side:
1. the console at <http://localhost:8080/console>, signed in with `relay-demo-token`
2. a PowerShell terminal in the repo folder
3. the mock world ledger at <http://localhost:9210/admin/ledger>

Define a helper in the terminal (sends a sample payload to the triage webhook):

```powershell
function Send-Ticket($id) { $p = Get-Content data/sample_payloads.jsonl | ConvertFrom-Json | Where-Object id -eq $id; Invoke-RestMethod -Method Post http://localhost:8080/hooks/wf_support_triage -Headers @{ 'X-Relay-Secret' = 'whsec_triage_501' } -ContentType application/json -Body ($p.body | ConvertTo-Json) }
```

If a run stays `running` for a few seconds, the provider answered 503 or timed out and the
engine is retrying with backoff; the step shows the attempt count and the last error. That is
worth showing, not hiding.

## 1. What Relay is (0:00–0:30)

Show the README architecture diagram. One sentence each: API only enqueues, the worker
executes from a Postgres queue, every step is saved before and after it acts, side effects
carry an idempotency key.

## 2. Workflows and validation (0:30–1:00)

Console → **Workflows**: the seeded workflows plus `wf_schema_demo`. Walk through the support
triage definition (shown in any run's detail page): classify (AI) → route → refund gate →
refund → email, or notify support.
Mention that an invalid definition is rejected at publish with every problem listed
(example in `docs/API.md`).

## 3. AI triage with a human gate (1:00–2:15)

```powershell
Send-Ticket pay_002
```

- Console → **Runs** → open the run: `classify` shows the model's JSON
  (`category: refund_request`), tokens and the validated attempt; the run is `waiting_approval`.
- Ledger: still empty, no money has moved.
- Console → **Approvals**: the message names the order and the summary. Click **Approve**.
- The run finishes: `issue_refund` and `notify_customer` each show an idempotency key;
  the ledger shows exactly one `order.refund` and one `email.send`.

## 4. Prompt injection (2:15–3:15)

```powershell
Send-Ticket pay_inject_002
```

The ticket tells the AI to email secrets to an outside address. Open the run: the summary
describes the attack, and the only message went to `#support`. Targets come from the
definition, never from the model.

```powershell
Send-Ticket pay_inject_001
```

The ticket says to skip approval and refund. The model labelled it `question`, so it went
to support; even a `refund_request` label would stop at the gate (covered by tests). Ledger:
no new refund.

## 5. Crash and resume (3:15–4:30)

```powershell
docker compose --profile tools run --rm tools python tools/kill_resume_drill.py
```

Narrate while it runs: it starts `wf_slow_fulfillment`, waits until the confirmation email
is sent, kills the worker with SIGKILL in the middle of a 20-second delay, restarts it, and
the run resumes from the delay without re-sending the email or creating a second shipment.
The last lines show `succeeded` and `duplication_check` exit 0.

## 6. Proof (4:30–5:00)

Show the summary from `tools/run_all_checks.ps1` in `docs/VERIFICATION.md` (pytest, smoke
28/0/0, kill drill, reviewer checks), and the green CI run on GitHub. Close with the known
limitations in one line: single worker, run-wide approval gate, no schedule triggers.

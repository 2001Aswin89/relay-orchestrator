# AGENTS.md — rules for any AI working on this repo

## Project
Relay: AI workflow orchestrator (Airtribe capstone). Python 3.12, FastAPI, PostgreSQL,
SQLAlchemy 2 + Alembic, httpx, jsonschema, React + Vite console, Docker Compose.
The plan is docs/PLAN.md. Progress and decisions are in docs/PROGRESS.md.
Cut list and daily gates: "Risks, contingency and the cut list" in docs/PLAN.md.

## Start of every session
1. Read this file, docs/PROGRESS.md, then the current step in docs/PLAN.md.
2. Run: git fetch origin; git status; git branch --show-current
3. Check `gh pr list --state all --limit 5` to see which step PRs are merged.
4. If the step in PROGRESS.md is merged, start the next step (Git rules below).
   If not, check out its branch and continue it.
5. Start the stack: docker compose up -d --build --wait api worker mockworld
   (never bare --wait: the init service exits by design)
6. Run the tests before changing anything: docker compose run --rm dev pytest -q

## Git rules (do these yourself, never ask the user to)
- One step = one permanent branch `step/sNN-slug` = one PR into main.
- Start a step: git fetch origin; git switch main; git pull --ff-only origin main;
  git switch -c step/sNN-slug
- If the previous PR is not merged: branch from the previous step branch and write
  "Stacked on #<PR>" at the top of the PR body.
- Commit after each passing sub-task: Conventional Commits with step scope,
  e.g. feat(s05): execute notify steps. Push after each commit.
- End a step: run its "Done when" checks, update docs/PROGRESS.md, commit, push,
  gh pr create --base main, gh pr checks --watch, then tell the user
  "SNN ready for review: <link>" and stop.
- If main moved: git merge origin/main into the step branch (never rebase).
- NEVER: force push, delete branches, rebase pushed commits, reset --hard pushed
  history, merge PRs (gh pr merge), commit to main, commit .env or secrets.

## Engineering rules
- Never modify data/, scripts/ or docs/brief/ (provided by Airtribe).
- Fixed API contract and the six run statuses must not change
  (docs/brief/docs/API_CONTRACT.md). Smoke test must stay green from S10 on.
- Persist, then act; persist, then advance. Side effects only after their step row
  and Idempotency-Key are committed.
- Lock order: run row first, then approval row, in every code path.
- Every external call has a timeout. Secrets never appear in responses or logs.
- Tests use TEST_DATABASE_URL (relay_test), truncate tables per test, start their
  own mock world, and call the executor in-process. Never depend on the live worker.
- Drills that use duplication_check.py: reset the ledger first and use unique
  payloads per run.
- Every change comes with tests. Lint: docker compose run --rm dev ruff check .
- If the plan is unclear or wrong, stop and ask; record the answer under
  Decisions in docs/PROGRESS.md. If a day's gate is at risk, follow the cut list.

## End of every session (even mid-step)
Commit and push work in progress (prefix the message with "wip:" only if tests
fail), update docs/PROGRESS.md "Next action", push.

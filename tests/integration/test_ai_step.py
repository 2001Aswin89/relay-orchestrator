import json
import logging

import pytest
from sqlalchemy import select, update

from relay.adapters.ai.fake import FakeAdapter
from relay.adapters.http_client import HttpClient
from relay.config import Settings
from relay.engine import claim
from relay.engine.errors import StepError
from relay.engine.executor import Executor
from relay.models import Run, Step, Workflow
from relay.runs import enqueue

WORKER = "test-worker"
AI_KEY = "AIzaFAKE-key-never-shown-123"
SCHEMA = {
    "type": "object",
    "properties": {"label": {"type": "string", "enum": ["a", "b"]}},
    "required": ["label"],
    "additionalProperties": False,
}
WF = {
    "id": "wf_ai",
    "name": "ai",
    "trigger": {"type": "manual"},
    "entry": "classify",
    "limits": {"max_steps": 10, "max_ai_tokens": 10000},
    "nodes": [
        {
            "id": "classify",
            "type": "ai",
            "next": "tell",
            "params": {"prompt": "Classify: {{trigger.body.text}}", "output_schema": SCHEMA},
        },
        {
            "id": "tell",
            "type": "notify",
            "params": {
                "channel": "chat",
                "to": "#ops",
                "message": "label={{nodes.classify.output.label}}",
            },
        },
    ],
}


@pytest.fixture(autouse=True)
def workflow(db):
    with db() as s:
        s.add(
            Workflow(
                id="wf_ai",
                name="ai",
                status="published",
                version=1,
                draft_definition=WF,
                published_definition=WF,
            )
        )
        s.commit()


def make_executor(db, mock_world, replies):
    settings = Settings(mock_world_url=mock_world, ai_api_key=AI_KEY)
    adapter = FakeAdapter(replies)
    ex = Executor(db, WORKER, settings=settings, http=HttpClient(5), ai=adapter)
    return ex, adapter


def run_once(db, ex, run_id=None, body=None):
    with db() as s:
        if run_id is None:
            run_id = enqueue(s, s.get(Workflow, "wf_ai"), "manual", body or {"text": "hello"}).id
            s.commit()
        s.execute(update(Run).where(Run.id == run_id).values(available_at=Run.created_at))
        s.commit()
        assert claim.claim(s, WORKER, 120) == run_id
    ex.process(run_id)
    with db() as s:
        run = s.get(Run, run_id)
        steps = s.scalars(select(Step).where(Step.run_id == run_id).order_by(Step.sequence)).all()
    return run, steps


def test_ai_output_feeds_later_steps_and_tokens_recorded(db, mock_world, client):
    ex, _ = make_executor(db, mock_world, ['{"label": "b"}'])
    run, steps = run_once(db, ex)
    assert run.status == "succeeded"
    assert steps[0].output == {"label": "b"}
    assert steps[1].resolved_input["message"] == "label=b"
    assert steps[0].tokens_prompt > 0 and steps[0].tokens_completion > 0
    assert run.ai_tokens_used == steps[0].tokens_prompt + steps[0].tokens_completion
    trace = client.get(f"/runs/{run.id}").json()
    assert trace["steps"][0]["tokens"]["prompt"] == steps[0].tokens_prompt
    assert trace["steps"][0]["ai_attempts"][0]["valid"] is True


def test_repair_recorded_in_trace(db, mock_world):
    ex, _ = make_executor(db, mock_world, ['{"label": "c"}', '{"label": "a"}'])
    run, steps = run_once(db, ex)
    assert run.status == "succeeded"
    assert [a["valid"] for a in steps[0].ai_attempts] == [False, True]
    assert run.ai_tokens_used == steps[0].tokens_prompt + steps[0].tokens_completion


def test_invalid_twice_fails_run_with_attempts_and_tokens(db, mock_world):
    ex, _ = make_executor(db, mock_world, ['{"label": "c"}', "nope"])
    run, steps = run_once(db, ex)
    assert run.status == "failed" and run.error["code"] == "ai_output_invalid"
    assert len(steps) == 1 and steps[0].status == "failed"
    assert len(steps[0].ai_attempts) == 2
    assert run.ai_tokens_used > 0


def test_transient_ai_error_retried_through_queue(db, mock_world):
    ex, adapter = make_executor(
        db,
        mock_world,
        [StepError("ai_provider_unavailable", "429", retryable=True), '{"label": "a"}'],
    )
    run, steps = run_once(db, ex)
    assert run.status == "running" and run.lease_owner is None
    assert steps[0].status == "running" and steps[0].error["code"] == "ai_provider_unavailable"
    run, steps = run_once(db, ex, run.id)
    assert run.status == "succeeded" and steps[0].attempt == 2
    assert len(adapter.calls) == 2


@pytest.fixture
def ai_key_env(monkeypatch):
    from relay.config import get_settings

    monkeypatch.setenv("AI_API_KEY", AI_KEY)
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("AI_API_KEY")
    get_settings.cache_clear()


def test_key_never_in_trace_or_logs(db, mock_world, client, caplog, ai_key_env):
    caplog.set_level(logging.DEBUG)
    leak = f"echo {AI_KEY}"
    ex, _ = make_executor(
        db,
        mock_world,
        [
            json.dumps({"label": "a"}),
        ],
    )
    run, _ = run_once(db, ex, body={"text": leak})
    body = client.get(f"/runs/{run.id}").text
    assert AI_KEY not in body
    assert AI_KEY not in caplog.text


def test_ai_not_configured_fails_step_not_engine(db, mock_world):
    settings = Settings(mock_world_url=mock_world, ai_provider="openai_compatible", ai_model="")
    ex = Executor(db, WORKER, settings=settings, http=HttpClient(5))
    run, steps = run_once(db, ex)
    assert run.status == "failed" and run.error["code"] == "ai_not_configured"

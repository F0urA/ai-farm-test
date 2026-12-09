"""The orchestrator splits one operator request. The model cannot insert unknown task types."""

import json

from fastapi.testclient import TestClient

from aifarm.api.app import create_app
from aifarm.cli.client import FarmClient
from aifarm.models.gateway import ModelResult
from test_farm import _enable, _seeded


def test_lead_assigns_a_research_task_and_rejects_an_unknown_type(store, tmp_path, monkeypatch):
    settings = _seeded(store, tmp_path)
    _enable(store, "security_research")
    app = create_app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    client.save_dialogue(
        {"provider": "ollama", "model": "tiny", "base_url": "http://127.0.0.1:11434/v1", "fallback_model": ""}
    )

    def fake_call(**kwargs):
        assert kwargs["provider"] == "ollama"
        payload = {
            "say": "Asking research to read the local service.",
            "assignments": [
                {
                    "task_type": "research_service",
                    "service": "synthetic",
                    "agent": "security-research",
                    "instruction": "Explain the can_read check. Do not write an exploit.",
                },
                {"task_type": "scan_network", "service": "synthetic", "agent": "security-research"},
            ],
        }
        return ModelResult(text=json.dumps(payload), prompt_tokens=2, completion_tokens=3, model="tiny", cost_micro=None)

    monkeypatch.setattr("aifarm.services.lead.call_provider", fake_call)
    body = client.lead([{"role": "user", "content": "Look at synthetic."}])
    assert "research" in body["say"].lower()
    assert body["assignments"][0]["ok"] is True
    assert body["assignments"][0]["agent"] == "security-research"
    assert body["assignments"][1]["ok"] is False
    tasks = {task["task_type"]: task for task in client.tasks()}
    assert set(tasks) == {"orchestrate", "research_service"}
    parent = tasks["orchestrate"]
    child = tasks["research_service"]
    assert parent["status"] == "succeeded"
    assert parent["id"] == body["task_id"]
    assert child["parent_id"] == parent["id"]
    assert child["status"] == "pending"
    assert child["assigned_agent_id"]
    assert child["input"]["brief"].startswith("Explain")


def test_lead_does_not_assign_when_the_agent_is_disabled(store, tmp_path, monkeypatch):
    settings = _seeded(store, tmp_path)
    app = create_app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    client.save_dialogue(
        {"provider": "ollama", "model": "tiny", "base_url": "http://127.0.0.1:11434/v1", "fallback_model": ""}
    )

    def fake_call(**_kwargs):
        payload = {
            "say": "Trying.",
            "assignments": [
                {"task_type": "research_service", "service": "synthetic", "agent": "security-research", "instruction": "read"}
            ],
        }
        return ModelResult(text=json.dumps(payload), prompt_tokens=1, completion_tokens=1, model="tiny")

    monkeypatch.setattr("aifarm.services.lead.call_provider", fake_call)
    body = client.lead([{"role": "user", "content": "Go."}])
    assert body["assignments"][0]["ok"] is False
    tasks = client.tasks()
    assert len(tasks) == 1
    assert tasks[0]["task_type"] == "orchestrate"
    assert tasks[0]["status"] == "failed"
    assert tasks[0]["id"] == body["task_id"]


def test_lead_answer_without_assignments_creates_no_task(store, tmp_path, monkeypatch):
    settings = _seeded(store, tmp_path)
    app = create_app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    client.save_dialogue(
        {"provider": "ollama", "model": "tiny", "base_url": "http://127.0.0.1:11434/v1", "fallback_model": ""}
    )

    def fake_call(**_kwargs):
        payload = {"say": "Nothing to assign.", "assignments": []}
        return ModelResult(text=json.dumps(payload), prompt_tokens=1, completion_tokens=1, model="tiny")

    monkeypatch.setattr("aifarm.services.lead.call_provider", fake_call)
    body = client.lead([{"role": "user", "content": "What agents are on?"}])
    assert body["assignments"] == []
    assert body["task_id"] is None
    assert client.tasks() == []

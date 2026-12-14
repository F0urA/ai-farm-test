"""Orchestrator text stays intact, workers take a model from the allow list, and the box has no shell."""

import json

import pytest
from fastapi.testclient import TestClient

from aifarm.api.app import create_app
from aifarm.cli.client import ApiError, FarmClient
from aifarm.domain.errors import ToolDenied
from aifarm.models.gateway import ModelResult, ScriptedModel
from aifarm.runtime.box import LocalBox, _cli_env, docker_argv
from aifarm.runtime.box_main import perform
from aifarm.runtime.runner import TaskRunner
from aifarm.services.assignment import compose_assignment, output_accepted
from aifarm.tools.sandbox import scrubbed_env
from langgraph.checkpoint.memory import MemorySaver
from test_farm import FIXED_RECORDS, _enable, _finding, _seeded


CARD = 'keep this "quote"\nand the next line'


def test_assignment_keeps_the_operator_text_and_appends_the_goal():
    text = compose_assignment("You review the local service.", CARD, "Read the access check.")
    assert text.index("You review the local service.") < text.index(CARD) < text.index("Read the access check.")
    assert CARD in text


def test_research_without_a_finding_is_not_accepted():
    assert output_accepted("research_service", {"note": "looks fine"}) is False
    assert output_accepted("research_service", {"finding": _finding("hypothesis")}) is True
    assert output_accepted("prepare_patch", {"worktree": "/tmp/work"}) is True
    assert output_accepted("prepare_patch", {}) is False


def test_docker_box_has_no_network_and_no_shell(tmp_path):
    argv = docker_argv("aifarm:local", tmp_path)
    assert "--network=none" in argv
    assert "--read-only" in argv
    joined = " ".join(argv)
    assert "bash" not in joined
    assert "sh -c" not in joined
    assert argv[-3:] == ["python", "-m", "aifarm.runtime.box_main"]
    with pytest.raises(ToolDenied):
        perform(tmp_path, {"action": "shell", "name": "bash"})


def test_box_env_drops_farm_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("FARM_API_TOKEN", "super-secret-token")
    monkeypatch.setenv("LLM_API_KEY", "super-secret-key")
    env = scrubbed_env(tmp_path)
    cli = _cli_env()
    assert "FARM_API_TOKEN" not in env
    assert "LLM_API_KEY" not in env
    assert "FARM_API_TOKEN" not in cli
    assert "LLM_API_KEY" not in cli


def test_orchestrator_settings_hide_the_key_and_reject_an_unknown_connection(store, tmp_path, monkeypatch):
    settings = _seeded(store, tmp_path)
    _enable(store, "security_research")
    app = create_app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    saved = client.save_connection(
        {
            "provider": "ollama",
            "model": "tiny",
            "base_url": "http://127.0.0.1:11434/v1",
            "api_key": "super-secret-key",
        }
    )
    other = client.save_connection(
        {
            "provider": "ollama",
            "model": "other",
            "base_url": "http://127.0.0.1:11434/v1",
        }
    )
    client.save_dialogue(
        {"provider": "ollama", "model": "tiny", "base_url": "http://127.0.0.1:11434/v1", "fallback_model": ""}
    )
    stored = client.request(
        "PUT",
        "/api/v1/orchestrator",
        {
            "prompt": "Prefer the research agent.",
            "task_prompt": CARD,
            "connection_ids": [saved["id"]],
            "model_connection_id": saved["id"],
        },
    )
    assert stored["task_prompt"] == CARD
    assert saved["id"] in stored["connection_ids"]
    public = json.dumps(client.request("GET", "/api/v1/orchestrator"))
    assert "super-secret-key" not in public

    def refuse(**kwargs):
        assert "Prefer the research agent." in kwargs["messages"][0]["content"]
        assert kwargs["messages"][0]["content"].index("Prefer the research agent.") < kwargs["messages"][0]["content"].index(
            "You are the lead"
        )
        return ModelResult(
            text=json.dumps(
                {
                    "say": "no",
                    "assignments": [
                        {
                            "task_type": "research_service",
                            "service": "synthetic",
                            "agent": "security-research",
                            "instruction": "read",
                            "connection_id": other["id"],
                        }
                    ],
                }
            ),
            prompt_tokens=1,
            completion_tokens=1,
            model="tiny",
        )

    monkeypatch.setattr("aifarm.services.lead.call_provider", refuse)
    body = client.lead([{"role": "user", "content": "Look."}])
    assert body["assignments"][0]["ok"] is False
    assert [task["task_type"] for task in client.tasks()] == ["orchestrate"]


def test_allowed_connection_is_stored_and_the_worker_sees_the_card(store, tmp_path, monkeypatch):
    settings = _seeded(store, tmp_path)
    _enable(store, "security_research")
    _enable(store, "patch_engineer")
    _enable(store, "patch_validator")
    app = create_app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    saved = client.save_connection(
        {"provider": "ollama", "model": "tiny", "base_url": "http://127.0.0.1:11434/v1"}
    )
    client.save_dialogue(
        {"provider": "ollama", "model": "tiny", "base_url": "http://127.0.0.1:11434/v1", "fallback_model": ""}
    )
    client.request(
        "PUT",
        "/api/v1/orchestrator",
        {
            "prompt": "",
            "task_prompt": CARD,
            "connection_ids": [saved["id"]],
            "model_connection_id": saved["id"],
        },
    )

    def assign(**_kwargs):
        return ModelResult(
            text=json.dumps(
                {
                    "say": "research",
                    "assignments": [
                        {
                            "task_type": "research_service",
                            "service": "synthetic",
                            "agent": "security-research",
                            "instruction": "Explain the can_read check.",
                        }
                    ],
                }
            ),
            prompt_tokens=1,
            completion_tokens=1,
            model="tiny",
        )

    monkeypatch.setattr("aifarm.services.lead.call_provider", assign)
    client.lead([{"role": "user", "content": "Look at synthetic."}])
    child = next(task for task in client.tasks() if task["task_type"] == "research_service")
    assert child["input"]["operator_prompt"] == CARD
    assert child["input"]["connection_id"] == saved["id"]
    assert child["input"]["orchestrator_goal"] == "Explain the can_read check."

    seen = []
    tools = []

    class Remember(ScriptedModel):
        def complete(self, *, model, messages, max_tokens, fallback_model=None, timeout=60):
            seen.append(messages)
            return super().complete(
                model=model,
                messages=messages,
                max_tokens=max_tokens,
                fallback_model=fallback_model,
                timeout=timeout,
            )

    class RecordingBox(LocalBox):
        def run_tool(self, name, permissions, arguments):
            tools.append(name)
            return super().run_tool(name, permissions, arguments)

        def run_unittest(self):
            tools.append("unittest")
            return super().run_unittest()

    def factory(workspace):
        return RecordingBox(workspace)

    model = Remember(
        responses=[
            json.dumps({"action": "final", "finding": _finding("confirmed")}),
            json.dumps({"action": "write_file", "path": "app/records.py", "content": FIXED_RECORDS}),
        ]
    )
    from aifarm.worker import Worker

    worker = Worker(store, TaskRunner(store, model, settings.data_dir, MemorySaver(), box_factory=factory))
    try:
        assert worker.tick(wait=True) == 1
        system = seen[0][0]["content"]
        assert system.index(CARD) < system.index("Explain the can_read check.")
        assert worker.tick(wait=True) == 1
        assert worker.tick(wait=True) == 1
    finally:
        worker.close()
    assert "write_file" in tools
    assert "unittest" in tools
    patch = store.list_patches()[0]
    assert patch.status.value == "validated"


def test_unknown_orchestrator_connection_is_rejected(store, tmp_path):
    settings = _seeded(store, tmp_path)
    app = create_app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    with pytest.raises(ApiError) as caught:
        client.request(
            "PUT",
            "/api/v1/orchestrator",
            {"prompt": "", "task_prompt": "", "connection_ids": ["c_missing"], "model_connection_id": ""},
        )
    assert caught.value.status == 422


def test_agent_model_comes_from_an_allowed_connection(store, tmp_path):
    settings = _seeded(store, tmp_path)
    agent = _enable(store, "security_research")
    app = create_app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    saved = client.save_connection(
        {"provider": "ollama", "model": "worker-model", "base_url": "http://127.0.0.1:11434/v1"}
    )
    client.request(
        "PUT",
        "/api/v1/orchestrator",
            {"prompt": "", "task_prompt": "", "connection_ids": [saved["id"]], "model_connection_id": saved["id"]},
    )
    updated = client.request("PATCH", f"/api/v1/agents/{agent.id}", {"connection_id": saved["id"]})
    assert updated["model"] == "worker-model"
    assert updated["connection_id"] == saved["id"]
    with pytest.raises(ApiError) as caught:
        client.request("PATCH", f"/api/v1/agents/{agent.id}", {"connection_id": "c_other"})
    assert caught.value.status == 422


def test_open_task_without_a_lead_model_creates_nothing(store, tmp_path):
    settings = _seeded(store, tmp_path)
    app = create_app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    service = client.services()[0]
    with pytest.raises(ApiError) as caught:
        client.request(
            "POST",
            "/api/v1/tasks/open",
            {"service_id": service["id"], "text": "Look at the service."},
        )
    assert caught.value.status == 409
    assert client.tasks() == []


def test_open_task_keeps_the_full_card_and_rejects_another_service(store, tmp_path, monkeypatch):
    from uuid import uuid4

    from aifarm.domain.schemas import Service

    settings = _seeded(store, tmp_path)
    other = Service(
        id=uuid4(),
        name="other",
        root_path=str(tmp_path),
        test_command=["python", "-m", "unittest"],
    )
    store.insert_service(other)
    app = create_app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    client.save_dialogue(
        {"provider": "ollama", "model": "tiny", "base_url": "http://127.0.0.1:11434/v1", "fallback_model": ""}
    )
    client.request(
        "PUT",
        "/api/v1/orchestrator",
        {
            "prompt": "",
            "task_prompt": "global-card-must-stay-off-this-task",
            "connection_ids": [],
            "model_connection_id": "",
        },
    )
    card = ("A" * 2000) + "TAIL-MARKER"
    seen = {}

    def assign(**kwargs):
        seen["messages"] = kwargs["messages"]
        return ModelResult(
            text=json.dumps(
                {
                    "say": "split",
                    "assignments": [
                        {"task_type": "research_service", "service": "synthetic", "instruction": "read the check"},
                        {"task_type": "research_service", "service": "other", "instruction": "ignore"},
                    ],
                }
            ),
            prompt_tokens=1,
            completion_tokens=1,
            model="tiny",
        )

    monkeypatch.setattr("aifarm.services.lead.call_provider", assign)
    service = next(item for item in client.services() if item["name"] == "synthetic")
    opened = client.request("POST", "/api/v1/tasks/open", {"service_id": service["id"], "text": card})
    assert opened["assignments"][0]["ok"] is True
    assert opened["assignments"][1]["ok"] is False
    assert opened["assignments"][1]["error"] == "service must be synthetic"
    sent = json.dumps(seen["messages"])
    assert "TAIL-MARKER" not in sent
    assert "A" * 2000 in sent
    tasks = client.tasks()
    parent = next(task for task in tasks if task["task_type"] == "orchestrate")
    child = next(task for task in tasks if task["task_type"] == "research_service")
    assert parent["input"]["operator_prompt"] == card
    assert child["input"]["operator_prompt"] == card
    assert child["input"]["operator_prompt"] != "global-card-must-stay-off-this-task"
    assert child["service_id"] == service["id"]
    assert all(task["service_id"] != str(other.id) for task in tasks)
    assert client.request("GET", "/api/v1/orchestrator")["task_prompt"] == "global-card-must-stay-off-this-task"

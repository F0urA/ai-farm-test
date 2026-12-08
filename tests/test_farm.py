"""Acceptance scenarios against PostgreSQL. The model is scripted, not a live provider."""

import json
import threading
from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver

from aifarm.api.app import create_app
from aifarm.config import Settings
from aifarm.domain.enums import ActualState, Command, DesiredState
from aifarm.models.gateway import ScriptedModel
from aifarm.runtime.runner import TaskRunner
from aifarm.seed import seed
from aifarm.services.manager import AgentManager
from aifarm.services.orchestrator import Orchestrator
from aifarm.storage.store import FarmStore
from aifarm.worker import Worker

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "synthetic_service"
FIXED_RECORDS = '''"""Replacement used only inside the patch worktree."""


def can_read(user_id: str, record: dict) -> bool:
    return record.get("owner_id") == user_id


def read_record(user_id: str, record: dict) -> dict:
    if not can_read(user_id, record):
        raise PermissionError("forbidden")
    return {"owner_id": record["owner_id"], "body": record["body"]}
'''


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url="postgresql://unused",
        api_token="test-token",
        data_dir=tmp_path / "data",
        fixture_dir=FIXTURE,
        allowed_roots=[FIXTURE.resolve(), (tmp_path / "data").resolve()],
    )


def _seeded(store, tmp_path: Path):
    settings = _settings(tmp_path)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    seed(store, settings)
    return settings


def _runner(store, model, data_dir: Path) -> TaskRunner:
    return TaskRunner(store, model, data_dir, MemorySaver())


def _enable(store, type_key: str):
    manager = AgentManager(store)
    agent = next(agent for agent in store.list_agents() if agent.type_key == type_key)
    manager.command(agent.id, Command.ENABLE)
    return agent


def _service_id(store) -> UUID:
    return store.get_service_by_name("synthetic").id


def test_two_agents_run_at_the_same_time(store, tmp_path):
    settings = _seeded(store, tmp_path)
    research = next(agent for agent in store.list_agents() if agent.type_key == "security_research")
    clone = AgentManager(store).clone(research.id, "research-b")
    AgentManager(store).command(research.id, Command.ENABLE)
    AgentManager(store).command(clone.id, Command.ENABLE)
    release = threading.Event()
    started: list[int] = []
    gate = threading.Lock()

    def overlap(_model):
        with gate:
            started.append(threading.get_ident())
            position = len(started)
        if position == 1:
            if not release.wait(3):
                raise RuntimeError("the second agent did not start while the first was inside the model call")
        else:
            release.set()

    model = ScriptedModel(
        responses=[
            json.dumps({"action": "final", "finding": _finding("hypothesis")}),
            json.dumps({"action": "final", "finding": _finding("hypothesis")}),
        ],
        on_call=overlap,
    )
    worker = Worker(store, _runner(store, model, settings.data_dir))
    try:
        worker.tick()
        service = _service_id(store)
        Orchestrator(store).submit({"task_type": "research_service", "service_id": service, "input": {"token_limit": 1000}})
        Orchestrator(store).submit({"task_type": "research_service", "service_id": service, "input": {"token_limit": 1000}})
        assert worker.tick(wait=True, wait_timeout=20) == 2
        assert [task.status.value for task in store.list_tasks()] == ["succeeded", "succeeded"]
        assert len(set(started)) == 2
    finally:
        worker.close()


def test_one_agent_failure_does_not_stop_the_other(store, tmp_path):
    settings = _seeded(store, tmp_path)
    research = next(agent for agent in store.list_agents() if agent.type_key == "security_research")
    clone = AgentManager(store).clone(research.id, "research-b")
    AgentManager(store).command(research.id, Command.ENABLE)
    AgentManager(store).command(clone.id, Command.ENABLE)
    model = ScriptedModel(responses=[json.dumps({"action": "final", "finding": _finding("hypothesis")})])

    class Boom:
        def __init__(self, inner, boom_id):
            self.inner = inner
            self.data_dir = inner.data_dir
            self.boom_id = boom_id

        def run(self, agent, task, control, resume=False):
            if agent.id == self.boom_id:
                raise RuntimeError("agent exploded")
            return self.inner.run(agent, task, control, resume=resume)

    worker = Worker(store, Boom(_runner(store, model, settings.data_dir), research.id))
    try:
        worker.tick()
        service = _service_id(store)
        Orchestrator(store).submit({"task_type": "research_service", "service_id": service, "input": {"token_limit": 1000}})
        Orchestrator(store).submit({"task_type": "research_service", "service_id": service, "input": {"token_limit": 1000}})
        worker.tick(wait=True)
        statuses = sorted(task.status.value for task in store.list_tasks())
        assert statuses == ["failed", "succeeded"]
    finally:
        worker.close()


def test_pipeline_keeps_the_service_tree_and_validates_the_worktree(store, tmp_path):
    settings = _seeded(store, tmp_path)
    original = (FIXTURE / "app" / "records.py").read_bytes()
    for type_key in ("security_research", "patch_engineer", "patch_validator"):
        _enable(store, type_key)
    model = ScriptedModel(
        responses=[
            json.dumps({"action": "final", "finding": _finding("confirmed")}),
            json.dumps({"action": "write_file", "path": "app/records.py", "content": FIXED_RECORDS}),
        ]
    )
    worker = Worker(store, _runner(store, model, settings.data_dir))
    try:
        worker.tick()
        Orchestrator(store).submit(
            {
                "task_type": "research_service",
                "service_id": _service_id(store),
                "input": {"token_limit": 4000},
            }
        )
        assert worker.tick(wait=True) == 1
        assert worker.tick(wait=True) == 1
        assert worker.tick(wait=True) == 1
        findings = store.list_findings()
        patches = store.list_patches()
        assert findings[0].status.value == "confirmed"
        assert patches[0].status.value == "validated"
        assert patches[0].diff
        assert (FIXTURE / "app" / "records.py").read_bytes() == original
        assert "return True" in original.decode()
    finally:
        worker.close()


def test_disabled_agent_survives_restart_and_takes_no_task(store, tmp_path):
    settings = _seeded(store, tmp_path)
    agent = _enable(store, "security_research")
    AgentManager(store).command(agent.id, Command.DISABLE)
    restarted = FarmStore(store.database_url)
    Worker(restarted, _runner(restarted, ScriptedModel([]), settings.data_dir)).recover()
    again = restarted.get_agent(agent.id)
    assert again.desired_state is DesiredState.DISABLED
    assert again.actual_state is ActualState.DISABLED
    Orchestrator(restarted).submit(
        {"task_type": "research_service", "service_id": restarted.get_service_by_name("synthetic").id, "input": {}}
    )
    worker = Worker(restarted, _runner(restarted, ScriptedModel([]), settings.data_dir))
    assert worker.tick(wait=True) == 0
    assert restarted.list_tasks()[0].status.value == "pending"
    restarted.close()
    worker.close()


def test_model_change_is_visible_without_a_new_process(store, tmp_path):
    settings = _seeded(store, tmp_path)
    agent = _enable(store, "security_research")
    model = ScriptedModel(
        responses=[
            json.dumps({"action": "final", "finding": _finding("hypothesis")}),
            json.dumps({"action": "final", "finding": _finding("hypothesis")}),
        ]
    )
    worker = Worker(store, _runner(store, model, settings.data_dir))
    try:
        worker.tick()
        service = _service_id(store)
        Orchestrator(store).submit({"task_type": "research_service", "service_id": service, "input": {"token_limit": 1000}})
        worker.tick(wait=True)
        AgentManager(store).update(agent.id, {"model": "model-b"})
        Orchestrator(store).submit({"task_type": "research_service", "service_id": service, "input": {"token_limit": 1000}})
        worker.tick(wait=True)
        assert model.calls == ["unconfigured", "model-b"] or model.calls[-1] == "model-b"
        assert "model-b" in model.calls
    finally:
        worker.close()


def test_cancel_keeps_partial_output_and_reassign_runs_on_the_clone(store, tmp_path):
    settings = _seeded(store, tmp_path)
    agent = _enable(store, "security_research")
    clone = AgentManager(store).clone(agent.id, "research-2")
    AgentManager(store).command(clone.id, Command.ENABLE)

    cancelled = {"done": False}

    def cancel_once(_model):
        if cancelled["done"]:
            return
        cancelled["done"] = True
        for task in store.list_tasks():
            if task.status.value == "running":
                store.request_cancel(task.id)

    model = ScriptedModel(
        responses=[
            json.dumps({"action": "tool", "name": "read_file", "arguments": {"path": "app/records.py"}}),
            json.dumps({"action": "final", "finding": _finding("hypothesis")}),
        ],
        on_call=cancel_once,
    )
    worker = Worker(store, _runner(store, model, settings.data_dir))
    try:
        worker.tick()
        task = Orchestrator(store).submit(
            {"task_type": "research_service", "service_id": _service_id(store), "input": {"token_limit": 1000}}
        )
        worker.tick(wait=True)
        stopped = store.get_task(task.id)
        assert stopped.status.value == "interrupted"
        assert stopped.output
        AgentManager(store).command(agent.id, Command.DISABLE)
        moved = Orchestrator(store).reassign(task.id, clone.id)
        assert moved.assigned_agent_id == clone.id
        assert moved.status.value == "pending"
        worker.tick(wait=True)
        assert store.get_task(task.id).status.value == "succeeded"
    finally:
        worker.close()


def test_token_limit_stops_a_second_call(store, tmp_path):
    settings = _seeded(store, tmp_path)
    agent = _enable(store, "security_research")
    AgentManager(store).update(agent.id, {"token_limit": 10, "per_call_token_cap": 10, "max_iterations": 4})
    model = ScriptedModel(
        responses=[
            json.dumps({"action": "tool", "name": "list_tree", "arguments": {}}),
            json.dumps({"action": "final", "finding": _finding("hypothesis")}),
        ]
    )
    worker = Worker(store, _runner(store, model, settings.data_dir))
    try:
        worker.tick()
        task = Orchestrator(store).submit(
            {"task_type": "research_service", "service_id": _service_id(store), "input": {"token_limit": 10}}
        )
        worker.tick(wait=True)
        finished = store.get_task(task.id)
        assert finished.status.value == "failed"
        assert finished.error == "budget"
        assert len(model.calls) == 1
    finally:
        worker.close()


def test_kill_switch_blocks_claims_and_api_stays_up(store, tmp_path):
    settings = _seeded(store, tmp_path)
    _enable(store, "security_research")
    app = create_app(settings, store)
    client = TestClient(app)
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/api/v1/control").status_code == 401
    headers = {"Authorization": "Bearer test-token"}
    worker = Worker(store, _runner(store, ScriptedModel([]), settings.data_dir))
    try:
        worker.tick()
        task = Orchestrator(store).submit(
            {"task_type": "research_service", "service_id": _service_id(store), "input": {"token_limit": 100}}
        )
        assert client.post("/api/v1/control/kill", headers=headers).json()["kill_switch"] is True
        assert worker.tick(wait=True) == 0
        assert store.get_task(task.id).status.value == "pending"
        assert client.get("/health").status_code == 200
        assert client.post("/api/v1/control/resume", headers=headers).json()["kill_switch"] is False
    finally:
        worker.close()


def test_cancel_pending_task(store, tmp_path):
    _seeded(store, tmp_path)
    task = Orchestrator(store).submit(
        {"task_type": "research_service", "service_id": _service_id(store), "input": {}}
    )
    cancelled = Orchestrator(store).cancel(task.id)
    assert cancelled.status.value == "cancelled"


def test_profile_standby_disables_agents(store, tmp_path):
    _seeded(store, tmp_path)
    _enable(store, "security_research")
    AgentManager(store).apply_profile("standby")
    for agent in store.list_agents():
        assert agent.desired_state is DesiredState.DISABLED


def _finding(status: str) -> dict:
    return {
        "status": status,
        "location": "app/records.py:can_read",
        "root_cause": "can_read does not compare the caller with the owner",
        "evidence": "tests/test_records.py expects PermissionError for a different user",
        "severity": "high",
        "confidence": 0.9,
        "recommendation": "Return true only when user_id equals the record owner_id",
    }

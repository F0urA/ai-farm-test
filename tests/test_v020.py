"""0.2.0 checks: lifecycle under a profile, one claim, cost, and sandbox edges."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from aifarm.domain.enums import ActualState, Command, DesiredState, TaskStatus
from aifarm.domain.errors import ToolDenied
from aifarm.models.gateway import ScriptedModel
from aifarm.runtime.runner import TaskRunner
from aifarm.services.budget import record_usage
from aifarm.services.manager import AgentManager
from aifarm.services.orchestrator import Orchestrator
from aifarm.storage.store import FarmStore
from aifarm.tools.sandbox import read_file, scrubbed_env
from aifarm.worker import Worker
from langgraph.checkpoint.memory import MemorySaver

from test_farm import FIXTURE, _enable, _finding, _seeded, _service_id


def _runner(store, model, data_dir: Path, checkpointer=None) -> TaskRunner:
    return TaskRunner(store, model, data_dir, checkpointer or MemorySaver())


def test_standby_during_a_call_does_not_mark_the_agent_disabled(store, tmp_path):
    settings = _seeded(store, tmp_path)
    agent = _enable(store, "security_research")
    started = threading.Event()

    def pause_profile(_model):
        started.set()
        AgentManager(store).apply_profile("standby")

    model = ScriptedModel(
        responses=[
            json.dumps({"action": "tool", "name": "list_tree", "arguments": {}}),
            json.dumps({"action": "final", "finding": _finding("hypothesis")}),
        ],
        on_call=pause_profile,
    )
    worker = Worker(store, _runner(store, model, settings.data_dir))
    try:
        worker.tick()
        task = Orchestrator(store).submit(
            {"task_type": "research_service", "service_id": _service_id(store), "input": {"token_limit": 1000}}
        )
        worker.tick(wait=True)
        live = store.get_agent(agent.id)
        finished = store.get_task(task.id)
        assert started.is_set()
        assert live.desired_state is DesiredState.DISABLED
        assert live.actual_state is ActualState.DISABLED
        assert finished.status.value == "interrupted"
        assert finished.cancel_requested
        assert len(model.calls) == 1
    finally:
        worker.close()


def test_standby_is_idempotent_and_manual_does_not_disable(store, tmp_path):
    _seeded(store, tmp_path)
    _enable(store, "security_research")
    manager = AgentManager(store)
    first = manager.apply_profile("standby")
    second = manager.apply_profile("standby")
    assert first["errors"] == []
    assert second["errors"] == []
    names = [agent.name for agent in store.list_agents()]
    assert names == [agent.name for agent in store.list_agents()]
    assert len(store.agents_by_type("security_research")) == 1
    manager.apply_profile("manual")
    research = next(agent for agent in store.list_agents() if agent.type_key == "security_research")
    assert research.desired_state is DesiredState.DISABLED
    assert store.get_flag("orchestration_mode") == "manual"


def test_balanced_enables_a_disabled_agent_without_a_second_copy(store, tmp_path):
    _seeded(store, tmp_path)
    manager = AgentManager(store)
    manager.apply_profile("standby")
    manager.apply_profile("balanced")
    manager.apply_profile("balanced")
    research = store.agents_by_type("security_research")
    assert len(research) == 1
    assert research[0].desired_state is DesiredState.IDLE
    assert research[0].actual_state is ActualState.STARTING


def test_concurrent_commands_leave_one_legal_state(store, tmp_path):
    _seeded(store, tmp_path)
    agent = _enable(store, "security_research")
    agent.actual_state = ActualState.RUNNING
    store.save_agent(agent)
    errors = []

    def run(command):
        try:
            AgentManager(store).command(agent.id, command)
        except Exception as exc:
            errors.append(type(exc).__name__)

    threads = [
        threading.Thread(target=run, args=(Command.DISABLE,)),
        threading.Thread(target=run, args=(Command.PAUSE,)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    fresh = store.get_agent(agent.id)
    legal = {
        (DesiredState.DISABLED, ActualState.STOPPING),
        (DesiredState.DISABLED, ActualState.DISABLED),
        (DesiredState.PAUSED, ActualState.PAUSING),
        (DesiredState.PAUSED, ActualState.PAUSED),
    }
    assert (fresh.desired_state, fresh.actual_state) in legal
    assert all(name in {"IllegalTransition", "Conflict"} for name in errors)


def test_two_workers_cannot_claim_one_task(store, tmp_path):
    _seeded(store, tmp_path)
    manager = AgentManager(store)
    first = _enable(store, "security_research")
    second = manager.clone(first.id, "research-b")
    manager.command(second.id, Command.ENABLE)
    manager.boot(first.id)
    manager.boot(second.id)
    Orchestrator(store).submit(
        {"task_type": "research_service", "service_id": _service_id(store), "input": {}}
    )
    claimed = []
    barrier = threading.Barrier(2)

    def take(agent_id):
        barrier.wait(3)
        claimed.append(store.claim_next(agent_id, 30))

    threads = [threading.Thread(target=take, args=(agent.id,)) for agent in (first, second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    winners = [task for task in claimed if task is not None]
    assert len(winners) == 1


def test_restart_keeps_partial_output_and_does_not_run_the_task_again(store, tmp_path):
    settings = _seeded(store, tmp_path)
    agent = _enable(store, "security_research")
    task = Orchestrator(store).submit(
        {"task_type": "research_service", "service_id": _service_id(store), "input": {"token_limit": 100}}
    )
    store.set_task_status(task.id, TaskStatus.RUNNING, assigned_agent_id=agent.id)
    store.save_task_output(task.id, {"partial": True, "note": "kept"})
    Worker(store, _runner(store, ScriptedModel([]), settings.data_dir)).recover()
    kept = store.get_task(task.id)
    assert kept.status is TaskStatus.INTERRUPTED
    assert kept.output.get("note") == "kept"
    worker = Worker(store, _runner(store, ScriptedModel([json.dumps({"action": "final", "finding": _finding("hypothesis")})]), settings.data_dir))
    try:
        assert worker.tick(wait=True) == 0
    finally:
        worker.close()
    assert store.get_task(task.id).status is TaskStatus.INTERRUPTED


def test_parallel_cap_claims_two_tasks_for_one_agent(store, tmp_path):
    settings = _seeded(store, tmp_path)
    agent = _enable(store, "security_research")
    AgentManager(store).update(agent.id, {"max_parallel_tasks": 2})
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
        Orchestrator(store).submit({"task_type": "research_service", "service_id": service, "input": {"token_limit": 1000}})
        worker.tick(wait=True)
        finished = [task.status.value for task in store.list_tasks()]
        assert finished.count("succeeded") == 2
        assert len(model.calls) == 2
    finally:
        worker.close()


def test_unknown_cost_is_not_reported_as_zero(store, tmp_path):
    _seeded(store, tmp_path)
    agent = _enable(store, "security_research")
    task = Orchestrator(store).submit(
        {"task_type": "research_service", "service_id": _service_id(store), "input": {}}
    )
    record_usage(
        store,
        agent_id=agent.id,
        task_id=task.id,
        model="scripted",
        prompt_tokens=3,
        completion_tokens=4,
        cost_micro=None,
    )
    record_usage(
        store,
        agent_id=agent.id,
        task_id=task.id,
        model="scripted",
        prompt_tokens=1,
        completion_tokens=1,
        cost_micro=2500,
    )
    usage = store.usage_for_task(task.id)
    assert usage.cost_micro is None
    assert usage.cost_known_micro == 2500
    assert usage.unknown_cost_calls == 1
    report = store.usage_report()
    assert report["farm"]["cost_micro"] is None
    assert report["by_model"][0]["key"] == "scripted"


def test_symlink_outside_the_workspace_is_rejected(tmp_path: Path):
    (tmp_path / "inside.txt").write_text("ok", encoding="utf-8")
    outside = tmp_path.parent / f"secret-{tmp_path.name}.txt"
    outside.write_text("secret", encoding="utf-8")
    (tmp_path / "leak").symlink_to(outside)
    try:
        with pytest.raises(ToolDenied):
            read_file(tmp_path, "leak", {"workspace:read"})
    finally:
        outside.unlink(missing_ok=True)


def test_unittest_environment_drops_farm_secrets(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("FARM_API_TOKEN", "super-secret")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    env = scrubbed_env(tmp_path)
    assert "FARM_API_TOKEN" not in env
    assert "LLM_API_KEY" not in env
    assert env["PYTHONPATH"] == str(tmp_path)


def test_farm_task_pauses_and_resumes_from_postgres(store, tmp_path):
    settings = _seeded(store, tmp_path)
    _enable(store, "security_research")
    from langgraph.checkpoint.postgres import PostgresSaver

    factory = PostgresSaver.from_conn_string(store.database_url)
    saver = factory.__enter__() if hasattr(factory, "__enter__") else factory
    saver.setup()
    model = ScriptedModel(
        responses=[json.dumps({"action": "tool", "name": "read_file", "arguments": {"path": "app/records.py"}})]
    )

    def pause_after_model(_model):
        agent = next(item for item in store.list_agents() if item.type_key == "security_research")
        AgentManager(store).command(agent.id, Command.PAUSE)

    model.on_call = pause_after_model
    worker = Worker(store, _runner(store, model, settings.data_dir, saver))
    task = Orchestrator(store).submit(
        {"task_type": "research_service", "service_id": _service_id(store), "input": {"token_limit": 1000}}
    )
    try:
        worker.tick()
        worker.tick(wait=True)
        paused = store.get_task(task.id)
        assert paused.status is TaskStatus.PAUSED
        assert paused.output.get("last_tool") == "read_file"
    finally:
        worker.close()
    script = Path(__file__).with_name("resume_farm_postgres.py")
    completed = subprocess.run(
        [sys.executable, str(script), store.database_url, str(task.id), str(settings.data_dir)],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
    )
    assert completed.returncode == 0, completed.stderr
    assert "status=succeeded" in completed.stdout
    assert "calls=1" in completed.stdout
    assert (FIXTURE / "app" / "records.py").read_text(encoding="utf-8")

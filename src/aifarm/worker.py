"""Worker loop. One failed agent does not stop the others or the API."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor, Future
from uuid import UUID

from aifarm.domain.enums import ActualState, DesiredState, TaskStatus
from aifarm.runtime.box import LocalBox
from aifarm.runtime.control import RunControl
from aifarm.runtime.runner import RunResult, TaskRunner
from aifarm.runtime.validate import validate_patch
from aifarm.services.farmlog import note
from aifarm.services.manager import AgentManager
from aifarm.services.orchestrator import Orchestrator
from aifarm.storage.store import FarmStore

log = logging.getLogger(__name__)


class Worker:
    def __init__(self, store: FarmStore, runner: TaskRunner, *, lease_seconds: int = 30, max_workers: int = 4) -> None:
        self.store = store
        self.runner = runner
        self.lease_seconds = lease_seconds
        self.manager = AgentManager(store)
        self.orchestrator = Orchestrator(store)
        self.pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="aifarm")
        self.futures: list[Future] = []
        self.local: set[UUID] = set()
        self._lock = threading.Lock()

    def recover(self) -> None:
        self.store.interrupt_inflight("worker_restart")
        self.store.reconcile_agents()

    def close(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)

    def tick(self, *, wait: bool = False, wait_timeout: float | None = None) -> int:
        from datetime import datetime, timezone

        self.store.set_flag("worker_heartbeat", datetime.now(timezone.utc).isoformat())
        self._reap()
        with self._lock:
            local_ids = list(self.local)
        self.store.expire_leases(local_ids)
        if self.store.kill_switch():
            self._cancel_local()
            if wait:
                self._wait(wait_timeout)
            return 0
        self._boot()
        started = 0
        for agent in self.store.list_agents():
            if agent.desired_state is not DesiredState.IDLE:
                continue
            if agent.actual_state not in {ActualState.IDLE, ActualState.RUNNING}:
                continue
            if agent.actual_state is ActualState.IDLE and self._resume_one(agent.id):
                started += 1
                continue
            while True:
                task = self.store.claim_next(agent.id, self.lease_seconds)
                if task is None:
                    break
                self._submit(agent.id, task.id, resume=False)
                started += 1
        if wait:
            self._wait(wait_timeout)
        return started

    def _boot(self) -> None:
        for agent in self.store.list_agents():
            if agent.desired_state is DesiredState.IDLE and agent.actual_state is ActualState.STARTING:
                self.manager.boot(agent.id)

    def _resume_one(self, agent_id: UUID) -> bool:
        task = self._paused_task(agent_id)
        if task is None:
            return False
        self.store.set_task_status(task.id, TaskStatus.RUNNING, assigned_agent_id=agent_id)
        agent = self.store.get_agent(agent_id)
        agent.actual_state = ActualState.RUNNING
        self.store.save_agent(agent)
        self._submit(agent_id, task.id, resume=True)
        return True

    def _paused_task(self, agent_id: UUID):
        for task in self.store.list_tasks():
            if task.assigned_agent_id == agent_id and task.status is TaskStatus.PAUSED and not task.cancel_requested:
                return task
        return None

    def _submit(self, agent_id: UUID, task_id: UUID, *, resume: bool) -> None:
        with self._lock:
            self.local.add(task_id)
        task = self.store.get_task(task_id)
        agent = self.store.get_agent(agent_id)
        kind = task.task_type if task else "?"
        who = agent.name if agent else str(agent_id)
        verb = "resumed" if resume else "started"
        note(self.store, "info", "worker", f"task {_short(task_id)}: {verb} {kind} agent {who}")
        self.futures.append(self.pool.submit(self._safe, agent_id, task_id, resume))

    def _safe(self, agent_id: UUID, task_id: UUID, resume: bool) -> None:
        try:
            agent = self.store.get_agent(agent_id)
            task = self.store.get_task(task_id)
            if agent is None or task is None:
                return
            control = RunControl(self.store, agent_id, task_id, self.lease_seconds)
            if task.task_type == "validate_patch":
                from pathlib import Path

                worktree = Path(str(task.input.get("worktree") or ""))
                factory = self.runner.box_factory or (lambda path: LocalBox(path))
                box = factory(worktree)
                try:
                    result = validate_patch(self.store, self.runner.data_dir, task, box=box)
                finally:
                    box.close()
            else:
                result = self.runner.run(agent, task, control, resume=resume)
            self._apply(agent_id, task_id, result)
        except Exception as exc:
            note(self.store, "error", "worker", f"task {_short(task_id)}: {type(exc).__name__}: {exc}")
            log.exception("agent %s failed task %s", agent_id, task_id, extra={"farmlog": True})
            self.store.finish_task(task_id, status=TaskStatus.FAILED, output={"partial": True}, error=str(exc))
            self.manager.settle(agent_id)
        finally:
            with self._lock:
                self.local.discard(task_id)

    def _apply(self, agent_id: UUID, task_id: UUID, result: RunResult) -> None:
        level = "info" if result.status == "succeeded" else "error" if result.status == "failed" else "warn"
        detail = f" {result.error}" if result.error else ""
        note(self.store, level, "worker", f"task {_short(task_id)}: {result.status}{detail}")
        task = self.store.get_task(task_id)
        output = result.output or (task.output if task else {})
        if result.status == "succeeded":
            updated = self.store.finish_task(task_id, status=TaskStatus.SUCCEEDED, output=output, confidence=_confidence(output))
            if updated:
                fresh = self.store.get_task(task_id)
                self.orchestrator.on_success(fresh, output)
        elif result.status == "paused":
            self.store.finish_task(task_id, status=TaskStatus.PAUSED, output=output)
            agent = self.store.get_agent(agent_id)
            agent.actual_state = ActualState.PAUSED
            self.store.save_agent(agent)
            return
        elif result.status == "interrupted":
            self.store.finish_task(task_id, status=TaskStatus.INTERRUPTED, output=output, error=result.error or "interrupted")
        else:
            self.store.finish_task(
                task_id,
                status=TaskStatus.FAILED,
                output=output,
                error=result.error or "failed",
            )
        self.manager.settle(agent_id)

    def _cancel_local(self) -> None:
        with self._lock:
            ids = list(self.local)
        for task_id in ids:
            self.store.request_cancel(task_id)

    def _reap(self) -> None:
        self.futures = [future for future in self.futures if not future.done()]

    def _wait(self, timeout: float | None) -> None:
        for future in list(self.futures):
            future.result(timeout=timeout)
        self._reap()


def _short(value) -> str:
    return str(value).split("-", 1)[0]


def run_forever(worker: Worker, poll_interval: float) -> None:
    import time

    worker.recover()
    while True:
        try:
            did = worker.tick()
        except Exception as exc:
            note(worker.store, "error", "worker", f"tick failed: {type(exc).__name__}: {exc}")
            log.exception("worker tick failed", extra={"farmlog": True})
            did = 0
        if did == 0:
            time.sleep(poll_interval)


def _confidence(output: dict):
    finding = output.get("finding") if isinstance(output, dict) else None
    if isinstance(finding, dict) and "confidence" in finding:
        return float(finding["confidence"])
    return None

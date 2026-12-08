"""Polled by the runtime between steps. Reads the database, not the model."""

from uuid import UUID

from aifarm.domain.enums import DesiredState
from aifarm.storage.store import FarmStore


class RunControl:
    def __init__(self, store: FarmStore, agent_id: UUID, task_id: UUID, lease_seconds: int) -> None:
        self.store = store
        self.agent_id = agent_id
        self.task_id = task_id
        self.lease_seconds = lease_seconds

    def poll(self) -> str:
        self.store.renew_lease(self.task_id, self.lease_seconds)
        if self.store.kill_switch():
            return "cancel"
        task = self.store.get_task(self.task_id)
        agent = self.store.get_agent(self.agent_id)
        if task is None or agent is None:
            return "cancel"
        if task.cancel_requested or agent.desired_state is DesiredState.DISABLED:
            return "cancel"
        if agent.desired_state is DesiredState.PAUSED or agent.actual_state.value == "PAUSING":
            return "pause"
        return "continue"

    def checkpoint(self, output: dict) -> None:
        self.store.save_task_output(self.task_id, output)

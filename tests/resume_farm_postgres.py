"""Resume one paused farm task from PostgresSaver in a new process.

The parent process starts the task and pauses it. This process must see the
tool result already stored in the checkpoint, then finish. A restart from
scratch would not contain that tool result.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import UUID

from aifarm.domain.enums import Command
from aifarm.models.gateway import ScriptedModel
from aifarm.runtime.runner import TaskRunner
from aifarm.services.manager import AgentManager
from aifarm.storage.store import FarmStore
from aifarm.worker import Worker


def main() -> None:
    database_url, task_id, data_dir = sys.argv[1:4]
    store = FarmStore(database_url)
    task = store.get_task(UUID(task_id))
    if task is None or task.assigned_agent_id is None:
        raise SystemExit("paused task is missing")
    AgentManager(store).command(task.assigned_agent_id, Command.RESUME)
    from langgraph.checkpoint.postgres import PostgresSaver

    factory = PostgresSaver.from_conn_string(database_url)
    saver = factory.__enter__() if hasattr(factory, "__enter__") else factory
    saver.setup()
    finding = {
        "status": "hypothesis",
        "location": "app/records.py:can_read",
        "root_cause": "can_read does not compare the caller with the owner",
        "evidence": "tests/test_records.py expects PermissionError for a different user",
        "severity": "high",
        "confidence": 0.9,
        "recommendation": "Return true only when user_id equals the record owner_id",
    }

    class CheckingModel(ScriptedModel):
        def complete(self, *, model, messages, max_tokens, fallback_model=None, timeout=60):
            blob = json.dumps(messages)
            if "Tool result" not in blob:
                raise RuntimeError("checkpoint did not keep the tool result")
            return super().complete(
                model=model,
                messages=messages,
                max_tokens=max_tokens,
                fallback_model=fallback_model,
                timeout=timeout,
            )

    model = CheckingModel(responses=[json.dumps({"action": "final", "finding": finding})])
    runner = TaskRunner(store, model, Path(data_dir), saver)
    worker = Worker(store, runner)
    try:
        worker.tick(wait=True)
        finished = store.get_task(UUID(task_id))
        print(f"status={finished.status.value}")
        print(f"calls={len(model.calls)}")
        print(f"error={finished.error}")
    finally:
        worker.close()
        store.close()


if __name__ == "__main__":
    main()

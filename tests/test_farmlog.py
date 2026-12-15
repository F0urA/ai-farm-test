"""The panel journal is the work stream, and it does not keep secrets."""

import json
import logging

from fastapi.testclient import TestClient

from aifarm.api.app import create_app
from aifarm.models.gateway import ScriptedModel
from aifarm.services.farmlog import install, note, scrub
from aifarm.services.orchestrator import Orchestrator
from aifarm.worker import Worker
from test_farm import _enable, _finding, _runner, _seeded, _service_id


def test_scrub_hides_secrets_and_keeps_token_counts():
    assert "sk-live-secret-value" not in scrub("model called sk-live-secret-value")
    assert "super-secret" not in scrub("token=super-secret")
    assert "Bearer abc" not in scrub("Authorization: Bearer abc.def")
    assert scrub("model tiny in 3 out 4") == "model tiny in 3 out 4"


def test_runtime_log_follows_the_task_and_drops_the_secret(store, tmp_path):
    settings = _seeded(store, tmp_path)
    _enable(store, "security_research")
    install(store)
    logging.getLogger("aifarm").info("listening on 0.0.0.0:8080")
    secret = "sk-live-secret-value"
    Orchestrator(store).submit(
        {
            "task_type": "research_service",
            "service_id": _service_id(store),
            "input": {"token_limit": 1000, "note": f"token={secret}"},
        }
    )
    model = ScriptedModel(
        responses=[
            json.dumps({"action": "tool", "name": "read_file", "arguments": {"path": "app/records.py"}}),
            json.dumps({"action": "final", "finding": _finding("confirmed")}),
        ]
    )
    worker = Worker(store, _runner(store, model, settings.data_dir))
    try:
        assert worker.tick(wait=True, wait_timeout=20) == 1
    finally:
        worker.close()

    rows = store.list_logs()
    text = "\n".join(row["text"] for row in rows)
    tags = {row["tag"] for row in rows}
    assert "listening on 0.0.0.0:8080" in text
    assert "started research_service" in text
    assert "read_file app/records.py" in text
    assert "confirmed high app/records.py:can_read" in text
    assert "succeeded" in text
    assert {"worker", "model", "tool", "finding"} <= tags
    assert secret not in text
    positions = [row["text"] for row in rows]
    started = next(i for i, line in enumerate(positions) if "started research_service" in line)
    called = next(i for i, line in enumerate(positions) if line.startswith("task ") and " in " in line and " out " in line)
    read = next(i for i, line in enumerate(positions) if "read_file app/records.py" in line)
    found = next(i for i, line in enumerate(positions) if "confirmed high" in line)
    done = next(i for i, line in enumerate(positions) if line.endswith(": succeeded"))
    assert started < called < read < found < done

    app = create_app(settings, store)
    client = TestClient(app)
    listed = client.get("/api/v1/logs", headers={"Authorization": f"Bearer {settings.api_token}"})
    assert listed.status_code == 200
    body = listed.json()
    assert any("read_file app/records.py" in row["text"] for row in body)
    assert secret not in listed.text
    note(store, "warn", "worker", "token=panel-secret-phrase")
    again = client.get("/api/v1/logs", headers={"Authorization": f"Bearer {settings.api_token}"})
    assert "panel-secret-phrase" not in again.text
    assert any("token=[redacted]" in row["text"] for row in again.json())

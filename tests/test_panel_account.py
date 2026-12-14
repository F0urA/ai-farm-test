"""Panel password, display name, and task templates. No live provider."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from aifarm.api.app import PANEL_USERNAME, create_app
from aifarm.config import Settings
from aifarm.domain.errors import Conflict, FarmError
from aifarm.services.panel_records import PanelRecords


class _Memory:
    def __init__(self) -> None:
        self.flags: dict = {}
        self.events: list[tuple] = []
        self.services: dict = {}
        self.rows: list[dict] = []

    def get_flag(self, key: str):
        return self.flags.get(key)

    def set_flag(self, key: str, value) -> None:
        self.flags[key] = value

    def audit(self, actor: str, action: str, entity_type: str, entity_id: str, detail: dict | None = None) -> None:
        self.events.append((actor, action, entity_id, detail or {}))

    def get_service(self, service_id):
        return self.services.get(service_id)

    def list_panel_records(self, kind: str) -> list[dict]:
        return [row for row in self.rows if row["kind"] == kind]

    def insert_panel_record(self, record_id, kind: str, name: str, body: dict) -> dict:
        row = {
            "id": record_id,
            "kind": kind,
            "name": name,
            "body": dict(body),
            "created_at": None,
            "updated_at": None,
        }
        self.rows.append(row)
        return row

    def get_panel_record(self, record_id):
        return next((row for row in self.rows if row["id"] == record_id), None)

    def save_panel_record(self, record_id, name: str, body: dict) -> dict:
        row = self.get_panel_record(record_id)
        row["name"] = name
        row["body"] = dict(body)
        return row

    def delete_panel_record(self, record_id) -> None:
        self.rows = [row for row in self.rows if row["id"] != record_id]


def test_panel_password_replaces_the_token_on_the_form_only(tmp_path):
    token = "farm-token-value"
    phrase = "panel-secret-phrase"
    store = _Memory()
    client = TestClient(create_app(_settings(tmp_path, token), store))
    headers = {"Authorization": f"Bearer {token}"}

    first = client.post("/api/v1/session", json={"username": PANEL_USERNAME, "password": token})
    assert first.status_code == 200
    assert first.json()["token"] == token

    named = client.put("/api/v1/profile", headers=headers, json={"display_name": "Лаборатория"})
    assert named.status_code == 200
    assert named.json() == {"display_name": "Лаборатория"}
    assert client.get("/api/v1/profile", headers=headers).json()["display_name"] == "Лаборатория"

    short = client.post(
        "/api/v1/password",
        headers=headers,
        json={"current_password": token, "new_password": "short"},
    )
    assert short.status_code == 400

    changed = client.post(
        "/api/v1/password",
        headers=headers,
        json={"current_password": token, "new_password": phrase},
    )
    assert changed.status_code == 200
    assert changed.json() == {"updated": True}
    assert phrase not in changed.text
    stored = str(store.flags["panel_password"])
    assert phrase not in stored
    assert token not in stored

    stale = client.post("/api/v1/session", json={"username": PANEL_USERNAME, "password": token})
    assert stale.status_code == 401
    fresh = client.post("/api/v1/session", json={"username": PANEL_USERNAME, "password": phrase})
    assert fresh.status_code == 200
    assert fresh.json()["token"] == token
    listed = client.get("/api/v1/connections", headers=headers)
    assert listed.status_code == 200

    blob = str(store.events)
    assert phrase not in blob
    assert token not in blob
    assert ("operator", "profile.password", "operator", {}) in store.events


def test_task_template_stores_the_service_and_the_card():
    service_id = uuid4()
    store = _Memory()
    store.services[service_id] = SimpleNamespace(id=service_id, name="synthetic")
    records = PanelRecords(store)
    saved = records.create(
        "task_template",
        "Разбор",
        {"service_id": str(service_id), "text": "Прочитай проверку доступа."},
    )
    assert saved["name"] == "Разбор"
    assert saved["body"]["service_id"] == str(service_id)
    assert saved["body"]["text"] == "Прочитай проверку доступа."

    with pytest.raises(Conflict, match="template name"):
        records.create("task_template", "разбор", {"service_id": str(service_id), "text": "Другой текст."})
    with pytest.raises(FarmError, match="unknown service"):
        records.create("task_template", "Пустой", {"service_id": str(uuid4()), "text": "Текст."})
    with pytest.raises(FarmError, match="task text"):
        records.create("task_template", "Длинный", {"service_id": str(service_id), "text": "x" * 16001})


def _settings(tmp_path, token: str) -> Settings:
    return Settings(database_url="postgresql://unused", api_token=token, data_dir=tmp_path, fixture_dir=tmp_path)

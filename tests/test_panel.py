"""Panel sign-in and the static login page. No database and no live provider."""

from __future__ import annotations

from fastapi.testclient import TestClient

from aifarm.api.app import PANEL_USERNAME, create_app
from aifarm.config import Settings


class _Audit:
    def __init__(self) -> None:
        self.events: list[tuple] = []

    def audit(self, actor: str, action: str, entity_type: str, entity_id: str, detail: dict | None = None) -> None:
        self.events.append((actor, action, entity_id, detail or {}))


def test_panel_login_serves_the_form_and_checks_the_token(tmp_path):
    password = "farm-token-value"
    audit = _Audit()
    app = create_app(_settings(tmp_path, password), audit)
    client = TestClient(app)

    page = client.get("/")
    assert page.status_code == 200
    assert 'id="username"' in page.text
    assert 'value="operator"' in page.text
    assert 'id="password"' in page.text
    assert 'id="agree-terms"' in page.text
    assert 'href="/dashboard/"' in page.text
    assert 'href="/chat/"' in page.text
    assert 'href="/system/llm/"' in page.text
    assert 'href="/system/agents/"' in page.text
    assert 'href="/system/skills/"' in page.text
    assert 'href="/system/tools/"' in page.text
    assert 'href="/system/mcp/"' in page.text
    assert 'href="/function/tasks/"' in page.text
    assert 'href="/function/findings/"' in page.text
    assert 'href="/system/logs/"' in page.text
    assert 'href="/system/settings/"' in page.text
    assert "aifarm.theme" in page.text
    assert password not in page.text
    for section in ("llm", "agents", "skills", "tools", "mcp", "logs", "settings"):
        routed = client.get(f"/system/{section}/")
        assert routed.status_code == 200
        assert 'href="/system/logs/"' in routed.text
    for section in ("tasks", "findings"):
        routed = client.get(f"/function/{section}/")
        assert routed.status_code == 200
        assert 'href="/function/tasks/"' in routed.text
    assert client.get("/function/assets/").status_code == 404
    for page_path in ("/dashboard/", "/chat/", "/chat/?c="):
        opened = client.get(page_path)
        assert opened.status_code == 200
        assert 'href="/dashboard/"' in opened.text
    missing = client.get("/system/other/")
    assert missing.status_code == 404
    operate = client.get("/panel/operate.js")
    assert operate.status_code == 200
    assert "Новая задача" in operate.text
    assert "По задачам" in operate.text
    assert "Смена пароля" in operate.text
    assert "/api/v1/logs?limit=1000" in operate.text
    assert "Живой журнал фермы" in operate.text
    assert "Действия панели" not in operate.text
    assert "subprocess" not in operate.text
    overview = client.get("/panel/overview.js")
    assert overview.status_code == 200
    assert "Общее состояние" in overview.text
    assert "Запись трафика не подключена." in overview.text
    assert "Новый диалог" in overview.text
    assert "subprocess" not in overview.text
    denied = client.get("/api/v1/overview")
    assert denied.status_code == 401
    denied_chat = client.post("/api/v1/conversations", json={"agent_id": "00000000-0000-0000-0000-000000000000"})
    assert denied_chat.status_code == 401
    script = client.get("/panel/system.js")
    assert script.status_code == 200
    assert "Профили моделей" in script.text
    assert "Повторы и пауза" in script.text
    assert "Промпт завершения" in script.text
    assert "Свой инструмент" in script.text
    assert "Добавить MCP" in script.text
    assert "subprocess" not in script.text
    assert client.get("/panel/app.css").status_code == 200
    assert client.get("/panel/secret.txt").status_code == 404

    wrong = client.post("/api/v1/session", json={"username": PANEL_USERNAME, "password": "nope"})
    assert wrong.status_code == 401
    assert password not in wrong.text
    assert audit.events == []

    other_name = client.post("/api/v1/session", json={"username": "someone", "password": password})
    assert other_name.status_code == 401

    ok = client.post("/api/v1/session", json={"username": PANEL_USERNAME, "password": password})
    assert ok.status_code == 200
    assert ok.json() == {"username": "operator", "token": password}
    assert audit.events == [("operator", "session.open", "operator", {})]

    headers = {"Authorization": f"Bearer {password}"}
    listed = client.get("/api/v1/connections", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["connections"] == []
    ids = {item["id"] for item in listed.json()["providers"]}
    assert {"chatgpt", "grok", "openai", "deepseek"} <= ids

    saved = client.post(
        "/api/v1/connections",
        headers=headers,
        json={"provider": "deepseek", "model": "deepseek-chat", "api_key": "sk-panel-secret"},
    )
    assert saved.status_code == 200
    assert "sk-panel-secret" not in saved.text
    chosen = client.post(f"/api/v1/connections/{saved.json()['id']}/use", headers=headers)
    assert chosen.status_code == 200
    assert chosen.json()["selected"] is True
    assert "sk-panel-secret" not in chosen.text
    blocked = client.post("/api/v1/connections/sign-in", headers=headers, json={"provider": "openai", "action": "start"})
    assert blocked.status_code == 409


def _settings(tmp_path, token: str) -> Settings:
    return Settings(database_url="postgresql://unused", api_token=token, data_dir=tmp_path, fixture_dir=tmp_path)

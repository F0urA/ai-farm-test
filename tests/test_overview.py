"""Dashboard totals and agent chat. The reply is text and does not call tools."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from aifarm.api.app import _conversation_call, create_app
from aifarm.config import Settings
from aifarm.domain.errors import Conflict, FarmError
from aifarm.services.conversations import ConversationManager, ReplyFailed
from aifarm.services.manager import AgentManager
from aifarm.services.overview import snapshot
from aifarm.services.skills import SkillManager


class _Reply:
    text = "Смотрю только дерево сервиса."
    model = "fake-model"
    prompt_tokens = 11
    completion_tokens = 7
    cost_micro = None


def test_unconfigured_agent_keeps_the_dialogue_model(tmp_path):
    settings = _settings(tmp_path)
    bare = SimpleNamespace(model="unconfigured", fallback_model=None)
    named = SimpleNamespace(model="agent-model", fallback_model="spare")
    assert _conversation_call(settings, bare)["model"] == "dialogue-model"
    chosen = _conversation_call(settings, named)
    assert chosen["model"] == "agent-model"
    assert chosen["fallback_model"] == "spare"
    assert _conversation_call(_settings(tmp_path, model=""), named) is None


def test_missing_model_does_not_store_the_message():
    class Store:
        def get_conversation(self, conversation_id):
            return {"id": conversation_id, "agent_id": "agent", "title": "", "agent_name": "A", "agent_key": "a"}

        def get_agent(self, agent_id):
            return SimpleNamespace(
                id=agent_id,
                model="unconfigured",
                fallback_model=None,
                system_prompt="Look.",
                per_call_token_cap=128,
                timeout_seconds=30,
                deleted_at=None,
            )

        def insert_message(self, *args, **kwargs):
            raise AssertionError("a missing model must not store a message")

        def skill_bodies_for_agent(self, agent_id):
            return []

    chats = ConversationManager(Store(), lambda agent: None, lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError()))
    with pytest.raises(Conflict, match="не настроена"):
        chats.send("conv", "привет")
    with pytest.raises(FarmError, match="Введите сообщение"):
        chats.send("conv", "  ")


def test_chat_stores_a_text_reply_and_the_dashboard_reads_it(store, tmp_path):
    agents = AgentManager(store)
    skills = SkillManager(store)
    agent = agents.create({"name": "reader", "type_key": "reader", "system_prompt": "Look.", "tools": ["read_file"]})
    skill = skills.create({"name": "notes", "description": "", "body": "Prefer the smallest check."})
    skills.bind(skill.id, [agent.id])
    seen = {}

    def complete(call, messages, max_tokens, timeout):
        seen["call"] = call
        seen["messages"] = messages
        seen["max_tokens"] = max_tokens
        return _Reply()

    chats = ConversationManager(store, lambda agent: {"model": "fake-model", "api_key": "sk-secret"}, complete)
    created = chats.create(agent.id, "")
    saved = chats.send(created["id"], "Что смотреть?")
    assert saved["message"]["content"] == _Reply.text
    assert saved["conversation"]["title"] == "Что смотреть?"
    roles = [item["role"] for item in seen["messages"]]
    assert roles == ["system", "user"]
    assert "tool" not in roles
    assert "Prefer the smallest check." in seen["messages"][0]["content"]
    assert "не вызываются" in seen["messages"][0]["content"]
    assert seen["call"]["api_key"] == "sk-secret"
    assert "sk-secret" not in seen["messages"][0]["content"]

    pinned = chats.update(created["id"], pinned=True)
    assert pinned["pinned"] is True
    renamed = chats.update(created["id"], title="Обход дерева")
    assert renamed["title"] == "Обход дерева"
    assert len(store.list_messages(created["id"])) == 2
    report = store.usage_report()
    assert report["dialogue"]["prompt_tokens"] == 11
    assert report["dialogue"]["completion_tokens"] == 7

    body = snapshot(store, _settings(tmp_path, model=""), days=7)
    assert body["traffic"] == {
        "count": 0,
        "recording": False,
        "detail": "Запись трафика не подключена.",
    }
    assert body["system"]["dialogue_configured"] is False
    assert body["system"]["pending_approvals"] == 0
    assert body["tokens"]["prompt"] == 11
    assert body["tokens"]["completion"] == 7
    assert body["tasks"]["total"] == 0
    assert body["services"]["count"] == 0
    assert body["findings"]["confirmed"] == 0

    def explode(call, messages, max_tokens, timeout):
        raise RuntimeError("provider said " + call["api_key"])

    broken = ConversationManager(store, lambda agent: {"model": "fake-model", "api_key": "sk-secret"}, explode)
    with pytest.raises(ReplyFailed, match="provider said") as failure:
        broken.send(created["id"], "ещё строка")
    assert "sk-secret" not in str(failure.value)
    assert [item["role"] for item in store.list_messages(created["id"])] == ["user", "assistant", "user"]

    app = create_app(_settings(tmp_path, model="", database_url=store.database_url), store)
    client = TestClient(app)
    headers = {"Authorization": "Bearer farm-token"}
    listed = client.get("/api/v1/conversations", headers=headers)
    assert listed.status_code == 200
    assert listed.json()[0]["title"] == "Обход дерева"
    assert "sk-secret" not in listed.text
    overview = client.get("/api/v1/overview?days=7", headers=headers)
    assert overview.status_code == 200
    assert overview.json()["traffic"]["detail"] == "Запись трафика не подключена."
    assert "sk-secret" not in overview.text

    chats.delete(created["id"])
    assert store.list_conversations() == []
    store.reset()
    assert store.list_conversations() == []
    assert store.overview(7)["tokens"]["prompt"] == 0


def _settings(tmp_path, *, model: str = "dialogue-model", database_url: str = "postgresql://unused") -> Settings:
    return Settings(
        database_url=database_url,
        api_token="farm-token",
        data_dir=tmp_path,
        fixture_dir=tmp_path,
        llm_base_url="http://models.example/v1" if model else "",
        llm_api_key="sk-test" if model else "",
        llm_model=model,
    )

"""Agent tool grants and text skills. No shell, no MCP, no live model."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from aifarm.api.app import create_app
from aifarm.config import Settings
from aifarm.domain.errors import Conflict, FarmError, IllegalTransition, NotFound
from aifarm.runtime.runner import system_content
from aifarm.services.manager import AgentManager
from aifarm.services.panel_records import _public, _validate
from aifarm.services.skills import SkillManager
from aifarm.tools.sandbox import KNOWN_TOOLS


def test_system_content_appends_skill_text_and_skips_blanks():
    text = system_content("Look at the tree.", ["  ", "Stay inside the worktree."])
    assert text == "Look at the tree.\n\nStay inside the worktree."
    assert system_content("Only the prompt.", []) == "Only the prompt."


def test_unknown_tool_is_rejected_before_save():
    class Store:
        def insert_agent(self, agent):
            raise AssertionError("unknown tool must not be stored")

        def audit(self, *args, **kwargs):
            raise AssertionError("unknown tool must not be audited")

    with pytest.raises(IllegalTransition, match="bash"):
        AgentManager(Store()).create({"name": "x", "type_key": "x", "tools": ["bash"]})


def test_blank_skill_name_is_rejected():
    class Store:
        def insert_skill(self, skill):
            raise AssertionError("blank name must not be stored")

    with pytest.raises(FarmError):
        SkillManager(Store()).create({"name": " \n "})


def test_saved_profile_hides_the_api_key_and_rejects_a_bad_tool_type():
    shown = _public({"id": "1", "kind": "llm_profile", "name": "main", "body": {"api_key": "sk-secret", "model": "m"}, "created_at": None, "updated_at": None})
    assert shown["body"]["key_set"] is True
    assert "api_key" not in shown["body"]
    assert "sk-secret" not in str(shown)
    with pytest.raises(FarmError):
        _validate("custom_tool", "probe", {"tool_kind": "nmap"}, previous=None)


def test_tool_catalog_is_the_workspace_set(tmp_path):
    app = create_app(_settings(tmp_path), object())
    client = TestClient(app)
    denied = client.get("/api/v1/tools")
    assert denied.status_code == 401
    listed = client.get("/api/v1/tools", headers={"Authorization": "Bearer farm-token"})
    assert listed.status_code == 200
    body = listed.json()
    assert [item["key"] for item in body] == list(KNOWN_TOOLS)
    assert {item["permission"] for item in body} <= {"workspace:read", "workspace:write"}
    assert "shell" not in listed.text
    assert "mcp" not in listed.text.lower()


def test_skill_binds_to_an_agent_and_reaches_the_prompt(store, tmp_path):
    agents = AgentManager(store)
    skills = SkillManager(store)
    agent = agents.create(
        {
            "name": "reader",
            "type_key": "reader",
            "system_prompt": "Look.",
            "tools": ["read_file"],
            "permissions": ["workspace:read"],
        }
    )
    skill = skills.create(
        {"name": "notes", "description": "how to read", "body": "Prefer the smallest check."}
    )
    bound = skills.bind(skill.id, [agent.id])
    assert bound.agent_ids == [agent.id]
    assert store.skill_bodies_for_agent(agent.id) == ["Prefer the smallest check."]
    assert system_content(agent.system_prompt, store.skill_bodies_for_agent(agent.id)).endswith(
        "Prefer the smallest check."
    )

    with pytest.raises(Conflict):
        skills.create({"name": "notes", "body": "again"})
    with pytest.raises(NotFound):
        skills.bind(skill.id, [uuid4()])

    cleared = agents.update(agent.id, {"fallback_model": ""})
    assert cleared.fallback_model is None
    with pytest.raises(IllegalTransition, match="nmap"):
        agents.update(agent.id, {"tools": ["read_file", "nmap"]})

    app = create_app(_settings(tmp_path, database_url=store.database_url), store)
    client = TestClient(app)
    headers = {"Authorization": "Bearer farm-token"}
    catalog = client.get("/api/v1/tools", headers=headers)
    assert catalog.status_code == 200
    patched = client.patch(
        f"/api/v1/agents/{agent.id}",
        headers=headers,
        json={"tools": ["read_file", "list_tree"]},
    )
    assert patched.status_code == 200
    assert patched.json()["tools"] == ["read_file", "list_tree"]
    removed = client.delete(f"/api/v1/skills/{skill.id}", headers=headers)
    assert removed.status_code == 200
    assert store.skill_bodies_for_agent(agent.id) == []


def _settings(tmp_path, database_url: str = "postgresql://unused") -> Settings:
    return Settings(
        database_url=database_url,
        api_token="farm-token",
        data_dir=tmp_path,
        fixture_dir=tmp_path,
    )

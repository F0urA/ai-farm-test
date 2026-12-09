"""Provider wiring and dialogue settings. No live provider is called."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aifarm.models.gateway import ModelResult
from aifarm.models.providers import build_litellm_kwargs
from aifarm.cli.client import FarmClient
from aifarm.cli.sessions import clear_messages, create_session
from test_farm import _seeded


def test_provider_kwargs_match_the_documented_wire():
    openai = build_litellm_kwargs(
        provider="openai", model="gpt-4.1-mini", base_url="", api_key="sk-test"
    )
    assert openai["model"] == "openai/gpt-4.1-mini"
    assert openai["api_base"] == "https://api.openai.com/v1"
    assert openai["api_key"] == "sk-test"
    anthropic = build_litellm_kwargs(provider="anthropic", model="claude-sonnet-4-5", base_url="", api_key="sk-ant")
    assert anthropic["model"] == "anthropic/claude-sonnet-4-5"
    assert "api_base" not in anthropic
    with pytest.raises(ValueError):
        build_litellm_kwargs(provider="custom", model="local", base_url="", api_key="k")


def test_dialogue_key_is_not_returned(store, tmp_path, monkeypatch):
    monkeypatch.setenv("AIFARM_CONFIG_DIR", str(tmp_path / "cfg"))
    settings = _seeded(store, tmp_path)
    app = _app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    saved = client.save_dialogue(
        {
            "provider": "ollama",
            "model": "tiny",
            "base_url": "http://127.0.0.1:11434/v1",
            "fallback_model": "",
            "api_key": "super-secret-key",
        }
    )
    assert saved["key_set"] is True
    assert "super-secret-key" not in json.dumps(saved)
    listed = json.dumps(client.models())
    assert "super-secret-key" not in listed
    secret = Path(settings.data_dir) / "model-secrets.json"
    assert secret.is_file()
    assert (secret.stat().st_mode & 0o777) == 0o600


def test_consult_answers_from_the_snapshot_only(store, tmp_path, monkeypatch):
    settings = _seeded(store, tmp_path)
    app = _app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    client.save_dialogue(
        {"provider": "ollama", "model": "tiny", "base_url": "http://127.0.0.1:11434/v1", "fallback_model": ""}
    )

    def fake_call(**kwargs):
        blob = json.dumps(kwargs["messages"])
        assert "security-research" in blob
        assert kwargs["provider"] == "ollama"
        return ModelResult(text="security-research is in the snapshot", prompt_tokens=3, completion_tokens=4, model="tiny", cost_micro=None)

    monkeypatch.setattr("aifarm.models.gateway.call_provider", fake_call)
    body = client.consult([{"role": "user", "content": "Which agents exist?"}], None)
    assert "security-research" in body["text"]
    report = client.usage()
    assert report["dialogue"]["calls"] == 1
    assert report["dialogue"]["cost_micro"] is None


def test_session_clear_keeps_server_tasks(tmp_path, monkeypatch):
    monkeypatch.setenv("AIFARM_CONFIG_DIR", str(tmp_path / "cfg"))
    row = create_session("local", "notes")
    row["messages"] = [{"role": "user", "content": "hello"}]
    clear_messages(row)
    assert row["messages"] == []


def test_harmless_prompts_are_distinct():
    rows = json.loads(Path("fixtures/harmless/prompts.json").read_text(encoding="utf-8"))
    assert len(rows) == 2
    assert rows[0]["prompt"] != rows[1]["prompt"]


def _app(settings, store):
    from aifarm.api.app import create_app

    return create_app(settings, store)

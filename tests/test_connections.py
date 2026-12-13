"""Connection catalog, saved keys, and subscription sign-in. No live provider is called."""

from __future__ import annotations

import json

import httpx
import pytest

from aifarm.config import Settings
from aifarm.models.account_oauth import openrouter_url, pkce_pair, require_loopback
from aifarm.models.connections import ConnectionBook
from aifarm.models.grok import request_device_code
from aifarm.models.profiles import ModelProfiles
from aifarm.models.providers import build_litellm_kwargs
from aifarm.models.subscriptions import prepare


def test_catalog_separates_subscription_from_api_key(tmp_path):
    catalog = {item["id"]: item for item in ConnectionBook(_settings(tmp_path)).view()["providers"]}
    assert catalog["chatgpt"]["auth"] == "subscription"
    assert catalog["grok"]["auth"] == "subscription"
    assert catalog["xai"]["auth"] == "api"
    assert catalog["openrouter"]["sign_in"] == "openrouter"
    assert catalog["anthropic"]["auth"] == "api"
    assert catalog["anthropic"]["sign_in"] == ""
    wired = build_litellm_kwargs(provider="grok", model="grok-4", base_url="", api_key="access-token")
    assert wired["api_base"] == "https://cli-chat-proxy.grok.com/v1"
    assert wired["model"] == "openai/grok-4"


def test_saved_api_key_is_not_returned_and_base_url_is_pinned(tmp_path):
    book = ConnectionBook(_settings(tmp_path))
    saved = book.save(
        {
            "provider": "openai",
            "model": "gpt-4.1-mini",
            "api_key": "sk-test-secret",
            "use_for_dialogue": True,
        }
    )
    blob = json.dumps(saved) + json.dumps(book.view())
    assert "sk-test-secret" not in blob
    assert saved["ready"] is True
    assert saved["selected"] is True
    secret = book.secret_path
    assert (secret.stat().st_mode & 0o777) == 0o600
    with pytest.raises(Exception):
        book.save({"provider": "openai", "model": "gpt-4.1-mini", "base_url": "https://evil.example/v1", "api_key": "sk-other"})


def test_saved_connection_can_become_the_dialogue_model(tmp_path):
    settings = _settings(tmp_path)
    book = ConnectionBook(settings)
    book.save({"provider": "openai", "model": "gpt-4.1-mini", "api_key": "sk-first-secret", "use_for_dialogue": True})
    second = book.save({"provider": "deepseek", "model": "deepseek-chat", "api_key": "sk-second-secret"})
    chosen = book.use(second["id"])
    assert chosen["selected"] is True
    assert "sk-second-secret" not in json.dumps(chosen)
    dialogue = ModelProfiles(settings).view()["dialogue"]
    assert dialogue["provider"] == "deepseek"
    assert dialogue["model"] == "deepseek-chat"
    assert dialogue["key_set"] is True
    assert dialogue.get("api_key") is None
    selected = [row["id"] for row in book.view()["connections"] if row["selected"]]
    assert selected == [second["id"]]


def test_grok_sign_in_keeps_the_device_code_and_token_on_the_server(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/device/code"):
            return httpx.Response(
                200,
                json={
                    "device_code": "device-secret",
                    "user_code": "ABCD-EFGH",
                    "verification_uri": "https://auth.x.ai/device",
                    "verification_uri_complete": "https://auth.x.ai/device?user_code=ABCD-EFGH",
                    "expires_in": 600,
                    "interval": 5,
                },
            )
        return httpx.Response(
            200,
            json={
                "access_token": "access-secret",
                "refresh_token": "refresh-secret",
                "expires_in": 3600,
                "scope": "openid grok-cli:access",
            },
        )

    book = ConnectionBook(_settings(tmp_path))
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        started = book.sign_in({"provider": "grok", "action": "start"}, http=http)
        assert started["user_code"] == "ABCD-EFGH"
        assert "device-secret" not in json.dumps(started)
        pending = book.sign_in({"provider": "grok", "action": "poll", "attempt_id": started["attempt_id"]}, http=http)
        assert pending["status"] == "authorized"
        assert "access-secret" not in json.dumps(pending)
        saved = book.sign_in(
            {
                "provider": "grok",
                "action": "finish",
                "attempt_id": started["attempt_id"],
                "model": "grok-4",
                "use_for_dialogue": True,
            }
        )
    assert "access-secret" not in json.dumps(saved) + json.dumps(book.view())
    dialogue = ModelProfiles(book.settings).view()["dialogue"]
    assert dialogue["provider"] == "grok"
    assert dialogue["key_set"] is True
    assert "access-secret" not in json.dumps(dialogue)
    call = ModelProfiles(book.settings).dialogue_call()
    assert call["api_key"] == "access-secret"
    assert call["base_url"] == "https://cli-chat-proxy.grok.com/v1"


def test_grok_without_plan_scope_is_not_saved(tmp_path):
    book = ConnectionBook(_settings(tmp_path))
    book._put_pending(
        "a_test",
        {
            "provider": "grok",
            "deadline": 9_999_999_999,
            "tokens": {"access_token": "access-secret", "refresh_token": "r", "expires_at": 9_999_999_999, "scopes": ["openid"], "client_id": "c"},
        },
    )
    with pytest.raises(Exception, match="not granted"):
        book.sign_in({"provider": "grok", "action": "finish", "attempt_id": "a_test", "model": "grok-4"})
    assert book.view()["connections"] == []


def test_openrouter_loopback_and_key_stays_in_the_secret_file(tmp_path):
    with pytest.raises(ValueError):
        require_loopback("https://evil.example/callback")
    verifier, challenge = pkce_pair()
    url = openrouter_url(redirect_uri="http://127.0.0.1:8765/auth/callback", challenge=challenge, state="state-1")
    assert url.startswith("https://openrouter.ai/auth?")
    assert verifier not in url

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"key": "sk-or-secret"})

    book = ConnectionBook(_settings(tmp_path))
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        started = book.sign_in(
            {"provider": "openrouter", "action": "start", "redirect_uri": "http://127.0.0.1:8765/auth/callback"}
        )
        assert "code_challenge=" in started["authorization_url"]
        exchanged = book.sign_in(
            {
                "provider": "openrouter",
                "action": "exchange",
                "attempt_id": started["attempt_id"],
                "code": "auth-code",
                "state": started["state"],
            },
            http=http,
        )
        assert "sk-or-secret" not in json.dumps(exchanged)
        saved = book.sign_in(
            {
                "provider": "openrouter",
                "action": "finish",
                "attempt_id": exchanged["attempt_id"],
                "model": "openai/gpt-4.1-mini",
                "use_for_dialogue": True,
            }
        )
    assert saved["provider"] == "openrouter"
    assert "sk-or-secret" not in json.dumps(book.view())
    stored = json.loads(book.secret_path.read_text(encoding="utf-8"))
    assert stored[saved["id"]]["api_key"] == "sk-or-secret"


def test_grok_refresh_updates_the_secret_without_showing_it(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    ModelProfiles(settings).save_dialogue(
        {
            "provider": "grok",
            "model": "grok-4",
            "base_url": "https://cli-chat-proxy.grok.com/v1",
            "grok": {
                "access_token": "old-access",
                "refresh_token": "old-refresh",
                "client_id": "client",
                "expires_at": 1,
                "scopes": ["grok-cli:access"],
            },
        }
    )

    def fake(**kwargs):
        assert kwargs["refresh_token"] == "old-refresh"
        return {
            "access_token": "new-access",
            "refresh_token": "new-refresh",
            "expires_at": 9_999_999_999,
            "expires_in": 3600,
            "scopes": ["grok-cli:access"],
        }

    monkeypatch.setattr("aifarm.models.grok.refresh_tokens", fake)
    call = prepare(ModelProfiles(settings).dialogue_call(), ModelProfiles(settings))
    assert call["api_key"] == "new-access"
    shown = json.dumps(ModelProfiles(settings).view())
    assert "new-access" not in shown
    assert "old-refresh" not in shown


def test_anthropic_key_saves_without_a_base_url(tmp_path):
    book = ConnectionBook(_settings(tmp_path))
    saved = book.save({"provider": "anthropic", "model": "claude-sonnet-4-5", "api_key": "sk-ant-secret"})
    assert saved["base_url"] == ""
    assert saved["ready"] is True
    assert "sk-ant-secret" not in json.dumps(book.view())
    with pytest.raises(Exception):
        book.save(
            {
                "provider": "anthropic",
                "model": "claude-sonnet-4-5",
                "base_url": "https://evil.example",
                "api_key": "sk-ant-other",
            }
        )
    with pytest.raises(Exception, match="no model list"):
        book.list_models(saved["id"])


def test_refreshed_subscription_expiry_stays_on_the_connection(tmp_path):
    book = ConnectionBook(_settings(tmp_path))
    saved = book.save(
        {
            "provider": "grok",
            "model": "grok-4",
            "grok": {
                "access_token": "old-access",
                "refresh_token": "old-refresh",
                "client_id": "client",
                "expires_at": 10,
                "scopes": ["grok-cli:access"],
            },
        }
    )
    book.replace_oauth(
        saved["id"],
        {"access_token": "new-access", "expires_at": 9_999_999_999, "scopes": ["grok-cli:access"]},
    )
    shown = book.view()
    assert "new-access" not in json.dumps(shown)
    row = shown["connections"][0]
    assert row["expires_at"] == 9_999_999_999
    assert row["ready"] is True
    stored = json.loads(book.secret_path.read_text(encoding="utf-8"))
    assert stored[saved["id"]]["oauth"]["access_token"] == "new-access"


def test_device_code_rejects_a_non_https_url():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "device_code": "device-secret",
                "user_code": "ABCD",
                "verification_uri": "http://evil.example/device",
                "expires_in": 600,
                "interval": 5,
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(RuntimeError):
            request_device_code(http=http)


def _settings(tmp_path) -> Settings:
    return Settings(database_url="postgresql://unused", api_token="token", data_dir=tmp_path, fixture_dir=tmp_path)

"""ChatGPT plan sign-in helpers. No live OpenAI call."""

import json

from fastapi.testclient import TestClient

from aifarm.api.app import create_app
from aifarm.cli.client import FarmClient
from aifarm.models.chatgpt import _read_sse, authorize_url, new_oauth_attempt, pkce_pair, plan_granted
from test_farm import _seeded


def test_pkce_challenge_has_no_padding():
    verifier, challenge = pkce_pair()
    assert verifier
    assert "=" not in challenge


def test_authorize_url_uses_the_official_endpoint():
    attempt = new_oauth_attempt()
    url = authorize_url(
        client_id="dynamic_agent_client",
        redirect_uri="http://127.0.0.1:1455/auth/callback",
        host_id="urn:uuid:test",
        attempt=attempt,
        agent_name="AI Farm",
    )
    assert url.startswith("https://auth.openai.com/api/accounts/authorize?")
    assert "chatgpt.tokens.use.direct" in url
    assert "dynamic_agent_client" in url
    assert "localhost" not in url


def test_plan_scope_and_sse_text():
    assert plan_granted({"scope": "openid chatgpt.tokens.use.direct"})
    assert not plan_granted({"scope": "openid profile"})
    raw = "\n".join(
        [
            'data: {"type":"response.output_text.delta","delta":"pon"}',
            'data: {"type":"response.output_text.delta","delta":"g"}',
            'data: {"type":"response.completed","response":{"usage":{"input_tokens":1,"output_tokens":1}}}',
        ]
    )
    text, usage, completed = _read_sse(raw)
    assert text == "pong"
    assert completed
    assert usage["output_tokens"] == 1


def test_chatgpt_token_is_not_returned(store, tmp_path):
    settings = _seeded(store, tmp_path)
    app = create_app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    saved = client.save_dialogue(
        {
            "provider": "chatgpt",
            "model": "from-account",
            "base_url": "https://api.openai.com/v1",
            "fallback_model": "",
            "chatgpt": {
                "access_token": "access-secret",
                "refresh_token": "refresh-secret",
                "client_id": "oaiapp_test",
                "expires_at": 9_999_999_999,
                "id_token": "id-secret",
                "scopes": ["openid", "chatgpt.tokens.use.direct"],
            },
        }
    )
    blob = json.dumps(saved) + json.dumps(client.models())
    assert "access-secret" not in blob
    assert "refresh-secret" not in blob
    assert saved["key_set"] is True
    assert saved["plan_usage"] is True

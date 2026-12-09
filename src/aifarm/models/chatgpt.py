"""Sign in with ChatGPT for the operator's own plan.

This follows OpenAI's open-source OAuth flow. It does not read browser cookies
or call ChatGPT's private backend. Plan usage requires the scope
chatgpt.tokens.use.direct. Inference uses the public Responses API.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlencode

import httpx

from aifarm.models.gateway import ModelResult

AUTHORIZE_URL = "https://auth.openai.com/api/accounts/authorize"
TOKEN_URL = "https://auth.openai.com/api/accounts/oauth/token"
RESPONSES_URL = "https://api.openai.com/v1/responses"
MODELS_URL = "https://api.openai.com/v1/models"
RESOURCE = "https://api.openai.com/v1"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
PLAN_SCOPE = "chatgpt.tokens.use.direct"


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return verifier, challenge


def new_oauth_attempt() -> dict:
    verifier, challenge = pkce_pair()
    return {
        "state": secrets.token_urlsafe(24),
        "nonce": secrets.token_urlsafe(24),
        "verifier": verifier,
        "challenge": challenge,
    }


def authorize_url(*, client_id: str, redirect_uri: str, host_id: str, attempt: dict, agent_name: str, id_token_hint: str = "") -> str:
    params = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": SCOPES,
        "resource": RESOURCE,
        "state": attempt["state"],
        "nonce": attempt["nonce"],
        "code_challenge_method": "S256",
        "code_challenge": attempt["challenge"],
        "ext_agent_host_id": host_id,
    }
    if client_id == "dynamic_agent_client":
        params["agent_name_hint"] = agent_name
    if id_token_hint:
        params["id_token_hint"] = id_token_hint
    return AUTHORIZE_URL + "?" + urlencode(params)


def exchange_code(*, client_id: str, code: str, verifier: str, redirect_uri: str, http: httpx.Client | None = None) -> dict:
    own = http is None
    client = http or httpx.Client(timeout=30)
    try:
        response = client.post(
            TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "client_id": client_id,
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": redirect_uri,
                "resource": RESOURCE,
            },
        )
    finally:
        if own:
            client.close()
    if response.status_code != 200:
        raise RuntimeError(f"ChatGPT token exchange failed ({response.status_code})")
    return response.json()


def refresh_tokens(*, client_id: str, refresh_token: str, http: httpx.Client | None = None) -> dict:
    own = http is None
    client = http or httpx.Client(timeout=30)
    try:
        response = client.post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "client_id": client_id,
                "refresh_token": refresh_token,
                "resource": RESOURCE,
            },
        )
    finally:
        if own:
            client.close()
    if response.status_code != 200:
        raise RuntimeError(f"ChatGPT token refresh failed ({response.status_code})")
    return response.json()


def plan_granted(token_body: dict) -> bool:
    scope = str(token_body.get("scope") or "")
    return PLAN_SCOPE in scope.split()


def list_model_slugs(access_token: str, *, http: httpx.Client | None = None) -> list[dict]:
    own = http is None
    client = http or httpx.Client(timeout=30)
    try:
        response = client.get(MODELS_URL, headers={"Authorization": f"Bearer {access_token}"})
    finally:
        if own:
            client.close()
    if response.status_code != 200:
        raise RuntimeError(f"ChatGPT model list failed ({response.status_code})")
    body = response.json()
    rows = body.get("models") or body.get("data") or []
    visible = []
    for row in rows:
        if row.get("visibility") not in {None, "list"}:
            continue
        slug = row.get("slug") or row.get("id")
        if slug:
            visible.append({"slug": slug, "display_name": row.get("display_name") or slug})
    return visible


def complete_with_plan(*, access_token: str, model: str, messages: list[dict], http: httpx.Client | None = None) -> ModelResult:
    """Stream the Responses API, as OpenAI requires for plan usage, then return the whole text."""

    own = http is None
    client = http or httpx.Client(timeout=90)
    try:
        with client.stream(
            "POST",
            RESPONSES_URL,
            headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
            json={
                "model": model,
                "input": [{"role": item["role"], "content": item["content"]} for item in messages if item.get("role") != "system" or True],
                "store": False,
                "stream": True,
            },
        ) as response:
            raw = response.read().decode()
            if response.status_code != 200:
                raise RuntimeError(f"ChatGPT response failed ({response.status_code})")
    finally:
        if own:
            client.close()
    text, usage, completed = _read_sse(raw)
    if not completed:
        raise RuntimeError("ChatGPT stream ended without response.completed")
    return ModelResult(
        text=text,
        prompt_tokens=int(usage.get("input_tokens") or 0),
        completion_tokens=int(usage.get("output_tokens") or 0),
        model=model,
        cost_micro=None,
    )


def _read_sse(payload: str) -> tuple[str, dict, bool]:
    parts: list[str] = []
    usage: dict = {}
    completed = False
    for line in payload.splitlines():
        if not line.startswith("data:"):
            continue
        data = line.split(":", 1)[1].strip()
        if not data or data == "[DONE]":
            continue
        try:
            event = json.loads(data)
        except json.JSONDecodeError:
            continue
        kind = str(event.get("type") or "")
        if kind == "response.output_text.delta":
            parts.append(str(event.get("delta") or ""))
        elif kind == "response.completed":
            completed = True
            response = event.get("response") or {}
            usage = response.get("usage") or {}
        elif kind in {"response.failed", "error"}:
            raise RuntimeError("ChatGPT response failed")
    return "".join(parts), usage, completed

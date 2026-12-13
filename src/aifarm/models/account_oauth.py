"""Browser sign-in that issues an API key for the operator's own account.

OpenRouter PKCE and Poe's external-application flow are documented by those
vendors. The verifier stays on the server. The callback is loopback only.
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
from urllib.parse import urlencode, urlparse

import httpx

OPENROUTER_AUTH = "https://openrouter.ai/auth"
OPENROUTER_KEYS = "https://openrouter.ai/api/v1/auth/keys"
POE_AUTH = "https://poe.com/oauth/authorize"
POE_TOKEN = "https://api.poe.com/token"


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return verifier, challenge


def new_state() -> str:
    return secrets.token_urlsafe(24)


def require_loopback(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1":
        raise ValueError("redirect must be http://127.0.0.1")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("redirect must be a bare loopback URL")
    if parsed.port is None:
        raise ValueError("redirect needs a port")
    return url


def openrouter_url(*, redirect_uri: str, challenge: str, state: str) -> str:
    require_loopback(redirect_uri)
    query = urlencode(
        {
            "callback_url": redirect_uri,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
        }
    )
    return OPENROUTER_AUTH + "?" + query


def exchange_openrouter(*, code: str, verifier: str, http: httpx.Client | None = None) -> str:
    own = http is None
    client = http or httpx.Client(timeout=30)
    try:
        response = client.post(
            OPENROUTER_KEYS,
            json={"code": code, "code_verifier": verifier, "code_challenge_method": "S256"},
        )
    finally:
        if own:
            client.close()
    if response.status_code != 200:
        raise RuntimeError(f"OpenRouter sign-in failed ({response.status_code})")
    key = str(response.json().get("key") or "")
    if not key:
        raise RuntimeError("OpenRouter sign-in did not return a key")
    return key


def poe_client_id() -> str:
    return os.environ.get("AIFARM_POE_CLIENT_ID", "").strip()


def poe_url(*, redirect_uri: str, challenge: str, state: str, client_id: str) -> str:
    require_loopback(redirect_uri)
    if not client_id:
        raise ValueError("Poe browser sign-in needs AIFARM_POE_CLIENT_ID. An API key still works.")
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "apikey:create",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return POE_AUTH + "?" + query


def exchange_poe(*, code: str, verifier: str, redirect_uri: str, client_id: str, http: httpx.Client | None = None) -> dict:
    own = http is None
    client = http or httpx.Client(timeout=30)
    try:
        response = client.post(
            POE_TOKEN,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "code_verifier": verifier,
            },
        )
    finally:
        if own:
            client.close()
    if response.status_code != 200:
        raise RuntimeError(f"Poe sign-in failed ({response.status_code})")
    body = response.json()
    key = str(body.get("api_key") or "")
    if not key:
        raise RuntimeError("Poe sign-in did not return a key")
    seconds = body.get("api_key_expires_in")
    expires_at = 0
    if seconds is not None:
        expires_at = int(seconds)
    return {"api_key": key, "expires_in": expires_at}

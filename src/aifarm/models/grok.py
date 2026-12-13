"""Sign in with an existing Grok or X subscription.

This is the device-code grant documented by the Grok CLI (RFC 8628) against
https://auth.x.ai. It does not read browser cookies. The default client id is
the public client in xAI's grok-build OAuth config; AIFARM_GROK_CLIENT_ID
replaces it. Inference uses the CLI chat proxy, which is what that login
authorizes, not the metered api.x.ai key.
"""

from __future__ import annotations

import os
import time

import httpx

ISSUER = "https://auth.x.ai"
DEVICE_URL = ISSUER + "/oauth2/device/code"
TOKEN_URL = ISSUER + "/oauth2/token"
DEFAULT_CLIENT_ID = "b1a00492-073a-47ea-816f-4c329264a828"
SCOPES = "openid profile email offline_access grok-cli:access api:access"
PLAN_SCOPE = "grok-cli:access"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
PROXY_BASE = "https://cli-chat-proxy.grok.com/v1"


def client_id() -> str:
    override = os.environ.get("AIFARM_GROK_CLIENT_ID", "").strip()
    return override or DEFAULT_CLIENT_ID


def request_device_code(*, http: httpx.Client | None = None) -> dict:
    own = http is None
    client = http or httpx.Client(timeout=30)
    try:
        response = client.post(
            DEVICE_URL,
            data={"client_id": client_id(), "scope": SCOPES, "referrer": "ai-farm"},
            headers={"x-grok-client-surface": "cli"},
        )
    finally:
        if own:
            client.close()
    if response.status_code != 200:
        raise RuntimeError(f"Grok device code failed ({response.status_code})")
    body = response.json()
    user_code = str(body.get("user_code") or "")
    verification = str(body.get("verification_uri") or "")
    complete = str(body.get("verification_uri_complete") or "")
    device = str(body.get("device_code") or "")
    if not device or not _user_code_ok(user_code) or not _https_url(verification):
        raise RuntimeError("Grok device code response was rejected")
    if complete and not _https_url(complete):
        raise RuntimeError("Grok device code response was rejected")
    interval = int(body.get("interval") or 5)
    expires_in = int(body.get("expires_in") or 600)
    if interval < 1 or expires_in < 1:
        raise RuntimeError("Grok device code response was rejected")
    return {
        "device_code": device,
        "user_code": user_code,
        "verification_uri": verification,
        "verification_uri_complete": complete,
        "interval": interval,
        "expires_in": expires_in,
        "client_id": client_id(),
    }


def poll_device_code(*, device_code: str, client: str, http: httpx.Client | None = None) -> dict:
    """One token request. The caller waits between polls."""

    own = http is None
    http_client = http or httpx.Client(timeout=30)
    try:
        response = http_client.post(
            TOKEN_URL,
            data={"grant_type": DEVICE_GRANT, "device_code": device_code, "client_id": client},
            headers={"x-grok-client-surface": "cli"},
        )
    finally:
        if own:
            http_client.close()
    if response.status_code == 200:
        return {"status": "authorized", "tokens": _token_body(response.json())}
    try:
        body = response.json()
    except Exception as exc:
        raise RuntimeError(f"Grok token poll failed ({response.status_code})") from exc
    error = str(body.get("error") or "")
    if error == "authorization_pending":
        return {"status": "pending"}
    if error == "slow_down":
        return {"status": "slow_down"}
    if error in {"access_denied", "expired_token"}:
        return {"status": "denied" if error == "access_denied" else "expired"}
    raise RuntimeError(f"Grok token poll failed ({response.status_code})")


def refresh_tokens(*, client: str, refresh_token: str, http: httpx.Client | None = None) -> dict:
    own = http is None
    http_client = http or httpx.Client(timeout=30)
    try:
        response = http_client.post(
            TOKEN_URL,
            data={"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client},
        )
    finally:
        if own:
            http_client.close()
    if response.status_code != 200:
        raise RuntimeError(f"Grok token refresh failed ({response.status_code})")
    return _token_body(response.json())


def plan_granted(token_body: dict) -> bool:
    scope = token_body.get("scope") or token_body.get("scopes") or ""
    if isinstance(scope, list):
        return PLAN_SCOPE in scope
    return PLAN_SCOPE in str(scope).split()


def _token_body(body: dict) -> dict:
    access = str(body.get("access_token") or "")
    if not access:
        raise RuntimeError("Grok token response had no access token")
    scope = body.get("scope") or ""
    scopes = scope.split() if isinstance(scope, str) else [str(item) for item in scope]
    return {
        "access_token": access,
        "refresh_token": str(body.get("refresh_token") or ""),
        "expires_in": int(body.get("expires_in") or 3600),
        "expires_at": int(time.time()) + int(body.get("expires_in") or 3600),
        "scopes": scopes,
        "client_id": client_id(),
    }


def _user_code_ok(value: str) -> bool:
    return bool(value) and all(char.isalnum() or char == "-" for char in value) and len(value) <= 64


def _https_url(value: str) -> bool:
    if any(ord(char) < 32 for char in value):
        return False
    return value.startswith("https://") and " " not in value

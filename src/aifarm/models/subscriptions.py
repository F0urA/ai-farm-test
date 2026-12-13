"""Refresh a saved subscription before a call. Tokens stay in the secret file."""

from __future__ import annotations

import time

from aifarm.models.profiles import ModelProfiles


def prepare(call: dict, profiles: ModelProfiles | None) -> dict:
    provider = str(call.get("provider") or "")
    if provider == "chatgpt":
        return _chatgpt(dict(call), profiles)
    if provider == "grok":
        return _grok(dict(call), profiles)
    return call


def _chatgpt(call: dict, profiles: ModelProfiles | None) -> dict:
    from aifarm.models.chatgpt import PLAN_SCOPE, plan_granted, refresh_tokens

    oauth = dict(call.get("oauth") or {})
    if PLAN_SCOPE not in (oauth.get("scopes") or []):
        raise RuntimeError("ChatGPT plan usage was not granted. Sign in again and allow plan usage.")
    if int(oauth.get("expires_at") or 0) < int(time.time()) + 120 and oauth.get("refresh_token"):
        refreshed = refresh_tokens(client_id=oauth["client_id"], refresh_token=oauth["refresh_token"])
        oauth["access_token"] = refreshed.get("access_token") or oauth.get("access_token")
        oauth["refresh_token"] = refreshed.get("refresh_token") or oauth.get("refresh_token")
        oauth["expires_at"] = int(time.time()) + int(refreshed.get("expires_in") or 3600)
        if refreshed.get("scope"):
            oauth["scopes"] = str(refreshed["scope"]).split()
        _store("chatgpt", oauth, call, profiles)
        if not plan_granted(refreshed) and PLAN_SCOPE not in (oauth.get("scopes") or []):
            raise RuntimeError("ChatGPT plan usage was not granted. Sign in again and allow plan usage.")
    call["oauth"] = oauth
    return call


def _grok(call: dict, profiles: ModelProfiles | None) -> dict:
    from aifarm.models.grok import PLAN_SCOPE, plan_granted, refresh_tokens

    oauth = dict(call.get("oauth") or {})
    if PLAN_SCOPE not in (oauth.get("scopes") or []):
        raise RuntimeError("Grok subscription access was not granted. Sign in again.")
    if int(oauth.get("expires_at") or 0) < int(time.time()) + 120 and oauth.get("refresh_token"):
        refreshed = refresh_tokens(client=oauth.get("client_id") or "", refresh_token=oauth["refresh_token"])
        oauth["access_token"] = refreshed.get("access_token") or oauth.get("access_token")
        if refreshed.get("refresh_token"):
            oauth["refresh_token"] = refreshed["refresh_token"]
        oauth["expires_at"] = int(refreshed.get("expires_at") or 0)
        if refreshed.get("scopes"):
            oauth["scopes"] = list(refreshed["scopes"])
        _store("grok", oauth, call, profiles)
        if not plan_granted(refreshed) and PLAN_SCOPE not in (oauth.get("scopes") or []):
            raise RuntimeError("Grok subscription access was not granted. Sign in again.")
    call["oauth"] = oauth
    call["api_key"] = str(oauth.get("access_token") or "")
    return call


def _store(provider: str, oauth: dict, call: dict, profiles: ModelProfiles | None) -> None:
    if profiles is None:
        return
    profiles.replace_oauth(provider, oauth)
    connection_id = str(call.get("connection_id") or "")
    if not connection_id:
        return
    from aifarm.models.connections import ConnectionBook

    ConnectionBook(profiles.settings).replace_oauth(connection_id, oauth)

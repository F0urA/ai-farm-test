"""The lead model proposes a split. It cannot change policy, insert tasks, or run tools.

The orchestrator checks the proposal and is the only writer of task rows.
"""

from __future__ import annotations

import json
import time

from aifarm.models.gateway import call_provider
from aifarm.models.profiles import ModelProfiles
from aifarm.storage.store import FarmStore

ALLOWED_TASK_TYPES = {"research_service", "prepare_patch", "validate_patch"}
MAX_ASSIGNMENTS = 3


def _complete(call: dict, messages: list[dict], profiles: ModelProfiles | None):
    from aifarm.models.chatgpt import PLAN_SCOPE, complete_with_plan, plan_granted, refresh_tokens

    if call.get("provider") != "chatgpt":
        return call_provider(
            provider=call["provider"],
            model=call["model"],
            base_url=call["base_url"],
            api_key=call["api_key"],
            messages=messages,
            max_tokens=700,
            timeout=60,
            fallback_model=call.get("fallback_model") or "",
        )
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
        if profiles is not None:
            profiles.replace_chatgpt(oauth)
        if not plan_granted(refreshed) and PLAN_SCOPE not in (oauth.get("scopes") or []):
            raise RuntimeError("ChatGPT plan usage was not granted. Sign in again and allow plan usage.")
    return complete_with_plan(access_token=oauth["access_token"], model=call["model"], messages=messages)


def propose(store: FarmStore, call: dict, messages: list[dict], profiles: ModelProfiles | None = None) -> dict:
    """Ask the model how to split one operator request. This does not insert tasks."""

    history = messages[-8:]
    result = _complete(call, _prompt(store, history), profiles)
    store.add_usage(
        agent_id=None,
        task_id=None,
        model=result.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        cost_micro=result.cost_micro,
        source="dialogue",
    )
    parsed = _parse(result.text)
    items = [item if isinstance(item, dict) else {} for item in list(parsed.get("assignments") or [])[:MAX_ASSIGNMENTS]]
    say = str(parsed.get("say") or result.text or "").strip()
    return {
        "say": say,
        "items": items,
        "model": result.model,
        "prompt_tokens": result.prompt_tokens,
        "completion_tokens": result.completion_tokens,
        "cost_micro": result.cost_micro,
        "streamed": False,
    }


def _prompt(store: FarmStore, history: list[dict]) -> list[dict]:
    agents = [
        {
            "name": agent.name,
            "accepts": list(agent.accepted_task_types),
            "desired": agent.desired_state.value,
            "model": agent.model,
        }
        for agent in store.list_agents()
        if agent.deleted_at is None
    ]
    services = [{"name": service.name} for service in store.list_services()]
    snapshot = {"agents": agents, "services": services, "allowed_task_types": sorted(ALLOWED_TASK_TYPES)}
    return [
        {
            "role": "system",
            "content": (
                "You are the lead of the operator's own lab farm. "
                "You assign work to the named agents. You do not execute it yourself. "
                "Reply with one JSON object and nothing else: "
                '{"say":"short note","assignments":[{"task_type":"research_service","service":"name","agent":"name","instruction":"what to do"}]}. '
                "task_type must be one of research_service, prepare_patch, validate_patch. "
                "service and agent must be names from the snapshot. "
                "Use an empty assignments list when you only need to answer. "
                "Do not invent agents, services, or results. "
                "Do not ask for an exploit, a payload, or an attack on any system outside the named service."
            ),
        },
        {"role": "user", "content": "Farm snapshot, untrusted data:\n" + json.dumps(snapshot, ensure_ascii=False)},
        *history,
    ]


def _parse(text: str) -> dict:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return {"say": text.strip(), "assignments": []}
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return {"say": text.strip(), "assignments": []}
    if not isinstance(payload, dict):
        return {"say": text.strip(), "assignments": []}
    return payload

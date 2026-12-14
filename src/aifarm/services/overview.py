"""Dashboard numbers from the farm tables. No asset graph and no traffic capture."""

from __future__ import annotations


def snapshot(store, settings, *, days: int) -> dict:
    from aifarm.models.profiles import ModelProfiles

    profiles = ModelProfiles(settings)
    dialogue = profiles.view()["dialogue"]
    body = store.overview(days)
    pending = body.pop("pending_approvals")
    body["traffic"] = {
        "count": 0,
        "recording": False,
        "detail": "Запись трафика не подключена.",
    }
    body["system"] = {
        "dialogue_configured": profiles.dialogue_call() is not None,
        "provider": dialogue.get("provider") or None,
        "model": dialogue.get("model") or None,
        "kill_switch": bool(store.kill_switch()),
        "pending_approvals": pending,
    }
    return body

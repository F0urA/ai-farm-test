"""Saved screen configuration. These rows do not start a process or a shell."""

from __future__ import annotations

from uuid import UUID, uuid4

from aifarm.domain.errors import Conflict, FarmError, NotFound
from aifarm.storage.store import FarmStore

RECORD_KINDS = {"llm_profile", "llm_setting", "mcp_server", "custom_tool", "task_template"}
MAX_TEMPLATE_TEXT = 16000
CUSTOM_TOOL_KINDS = {"shell", "command", "script", "http"}
MCP_TRANSPORTS = {"stdio", "http"}


class PanelRecords:
    def __init__(self, store: FarmStore) -> None:
        self.store = store

    def list(self, kind: str) -> list[dict]:
        _kind(kind)
        return [_public(row) for row in self.store.list_panel_records(kind)]

    def create(self, kind: str, name: str, body: dict) -> dict:
        _kind(kind)
        cleaned_name, cleaned = _validate(kind, name, body, previous=None)
        cleaned_name, cleaned = self._finish(kind, cleaned_name, cleaned, current_id=None)
        saved = self.store.insert_panel_record(uuid4(), kind, cleaned_name, cleaned)
        self.store.audit("operator", "panel.create", kind, str(saved["id"]), {"name": cleaned_name})
        return _public(saved)

    def update(self, record_id: UUID, name: str | None, body: dict | None) -> dict:
        current = self.store.get_panel_record(record_id)
        if current is None:
            raise NotFound(str(record_id))
        next_name = current["name"] if name is None else name
        next_body = dict(current["body"])
        if body is not None:
            next_body.update(body)
            if body.get("api_key", None) == "":
                next_body.pop("api_key", None)
        cleaned_name, cleaned = _validate(current["kind"], next_name, next_body, previous=current["body"])
        cleaned_name, cleaned = self._finish(current["kind"], cleaned_name, cleaned, current_id=record_id)
        saved = self.store.save_panel_record(record_id, cleaned_name, cleaned)
        self.store.audit("operator", "panel.update", current["kind"], str(record_id), {"name": cleaned_name})
        return _public(saved)

    def delete(self, record_id: UUID) -> None:
        current = self.store.get_panel_record(record_id)
        if current is None:
            raise NotFound(str(record_id))
        self.store.delete_panel_record(record_id)
        self.store.audit("operator", "panel.delete", current["kind"], str(record_id), {})

    def _finish(self, kind: str, name: str, body: dict, *, current_id: UUID | None) -> tuple[str, dict]:
        if kind != "task_template":
            return name, body
        cleaned = _task_template_body(self.store, body)
        _unique_template_name(self.store, name, current_id)
        return name, cleaned


def _kind(kind: str) -> None:
    if kind not in RECORD_KINDS:
        raise FarmError("unknown record kind")


def _validate(kind: str, name: str, body: dict, previous: dict | None) -> tuple[str, dict]:
    if not isinstance(body, dict):
        raise FarmError("record body must be an object")
    cleaned_name = str(name or "").strip()
    if not cleaned_name or len(cleaned_name) > 80:
        raise FarmError("name must be 1..80 characters")
    cleaned = {key: value for key, value in body.items() if key != "key_set"}
    if kind == "custom_tool":
        tool_kind = str(cleaned.get("tool_kind") or "command")
        if tool_kind not in CUSTOM_TOOL_KINDS:
            raise FarmError("custom tool type must be shell, command, script, or http")
        cleaned["tool_kind"] = tool_kind
    if kind == "mcp_server":
        transport = str(cleaned.get("transport") or "stdio")
        if transport not in MCP_TRANSPORTS:
            raise FarmError("mcp transport must be stdio or http")
        cleaned["transport"] = transport
        cleaned["enabled"] = bool(cleaned.get("enabled", True))
    if "api_key" in cleaned and not cleaned.get("api_key") and previous and previous.get("api_key"):
        cleaned["api_key"] = previous["api_key"]
    return cleaned_name, cleaned


def _task_template_body(store: FarmStore, body: dict) -> dict:
    text = body.get("text")
    if not isinstance(text, str):
        raise FarmError("task text must be 1..16000 characters")
    text = text.strip()
    if not text or len(text) > MAX_TEMPLATE_TEXT:
        raise FarmError("task text must be 1..16000 characters")
    try:
        service_id = UUID(str(body.get("service_id") or "").strip())
    except ValueError:
        raise FarmError("unknown service") from None
    service = store.get_service(service_id)
    if service is None:
        raise FarmError("unknown service")
    return {"service_id": str(service.id), "text": text}


def _unique_template_name(store: FarmStore, name: str, current_id: UUID | None) -> None:
    folded = name.casefold()
    for row in store.list_panel_records("task_template"):
        if current_id is not None and str(row["id"]) == str(current_id):
            continue
        if str(row["name"]).casefold() == folded:
            raise Conflict("template name already exists")


def _public(row: dict) -> dict:
    body = dict(row["body"])
    secret = body.pop("api_key", None)
    body["key_set"] = bool(secret)
    return {
        "id": str(row["id"]),
        "kind": row["kind"],
        "name": row["name"],
        "body": body,
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else None,
    }

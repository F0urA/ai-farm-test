"""Operator chat sessions. These are not LangGraph task checkpoints."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from aifarm.cli.config import config_dir
from aifarm.cli.sanitize import plain


def _path() -> Path:
    return config_dir() / "sessions.json"


def _load() -> list[dict]:
    path = _path()
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data) if isinstance(data, list) else []


def _save(rows: list[dict]) -> None:
    path = _path()
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_session(connection: str, title: str = "session") -> dict:
    row = {
        "id": uuid4().hex[:12],
        "title": title,
        "connection": connection,
        "created_at": _now(),
        "updated_at": _now(),
        "context_agent": None,
        "messages": [],
        "commands": [],
    }
    rows = _load()
    rows.append(row)
    _save(rows)
    return row


def list_sessions() -> list[dict]:
    return _load()


def get_session(session_id: str) -> dict | None:
    for row in _load():
        if row["id"] == session_id or row["id"].startswith(session_id):
            return row
    return None


def save_session(row: dict) -> None:
    rows = _load()
    row["updated_at"] = _now()
    replaced = False
    for index, item in enumerate(rows):
        if item["id"] == row["id"]:
            rows[index] = row
            replaced = True
            break
    if not replaced:
        rows.append(row)
    _save(rows)


def clear_messages(row: dict) -> None:
    row["messages"] = []
    save_session(row)


def delete_session(session_id: str) -> bool:
    rows = _load()
    kept = [row for row in rows if row["id"] != session_id]
    if len(kept) == len(rows):
        return False
    _save(kept)
    return True


def remember(row: dict, *, role: str, text: str, secrets: tuple[str, ...] = ()) -> None:
    row.setdefault("messages", []).append({"role": role, "content": plain(text, secrets=secrets), "at": _now()})
    row["messages"] = row["messages"][-200:]
    save_session(row)


def remember_command(row: dict, text: str, secrets: tuple[str, ...] = ()) -> None:
    row.setdefault("commands", []).append(plain(text, secrets=secrets))
    row["commands"] = row["commands"][-200:]
    save_session(row)


def export_session(row: dict, kind: str) -> str:
    if kind == "json":
        return json.dumps(row, ensure_ascii=False, indent=2)
    lines = [f"# {row.get('title', 'session')}", "", f"id: {row.get('id')}", ""]
    for message in row.get("messages") or []:
        lines.append(f"**{message.get('role', 'note')}:** {message.get('content', '')}")
        lines.append("")
    return "\n".join(lines)

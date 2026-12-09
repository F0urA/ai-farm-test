"""Local connection settings. The token is not stored in shell history."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from pydantic import BaseModel, Field


class Connection(BaseModel):
    url: str
    tls_verify: bool = True
    timeout: float = 30.0


class SettingsFile(BaseModel):
    active: str = "local"
    connections: dict[str, Connection] = Field(default_factory=dict)
    language: str = "en"
    theme: str = "dark"
    dialog_model: str = ""


def config_dir() -> Path:
    override = os.environ.get("AIFARM_CONFIG_DIR", "").strip()
    path = Path(override) if override else Path.home() / ".config" / "aifarm"
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    return path


def _settings_path() -> Path:
    return config_dir() / "config.json"


def _secret_path() -> Path:
    return config_dir() / "credentials.json"


def load_settings() -> SettingsFile:
    path = _settings_path()
    if not path.is_file():
        return SettingsFile()
    return SettingsFile.model_validate(json.loads(path.read_text(encoding="utf-8")))


def load_tokens() -> dict[str, str]:
    path = _secret_path()
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(key): str(value) for key, value in data.items()}


def save_settings(settings: SettingsFile) -> None:
    path = _settings_path()
    path.write_text(settings.model_dump_json(indent=2) + "\n", encoding="utf-8")
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def save_token(name: str, token: str) -> str:
    """Prefer the system keyring. Fall back to a mode-0600 file. Return where it went."""

    try:
        import keyring  # type: ignore

        keyring.set_password("aifarm", name, token)
        tokens = load_tokens()
        tokens.pop(name, None)
        _write_tokens(tokens)
        return "keyring"
    except Exception:
        tokens = load_tokens()
        tokens[name] = token
        _write_tokens(tokens)
        return "file"


def read_token(name: str) -> str:
    env = os.environ.get("AIFARM_TOKEN", "").strip()
    if env:
        return env
    try:
        import keyring  # type: ignore

        found = keyring.get_password("aifarm", name)
        if found:
            return found
    except Exception:
        pass
    return load_tokens().get(name, "")


def _write_tokens(tokens: dict[str, str]) -> None:
    path = _secret_path()
    path.write_text(json.dumps(tokens, indent=2) + "\n", encoding="utf-8")
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def active_connection() -> tuple[str, Connection, str]:
    settings = load_settings()
    name = os.environ.get("AIFARM_CONNECTION", "").strip() or settings.active or "local"
    stored = settings.connections.get(name)
    url = os.environ.get("AIFARM_URL", "").strip()
    if url:
        connection = Connection(url=url, tls_verify=True if stored is None else stored.tls_verify)
    else:
        connection = stored
    if connection is None:
        raise RuntimeError("no connection is configured; run aifarm connect")
    token = read_token(name)
    if not token:
        raise RuntimeError(f"no token stored for connection {name}")
    return name, connection, token

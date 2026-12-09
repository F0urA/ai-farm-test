"""CLI client tests against the real API app, not a fake farm."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from aifarm.api.app import create_app
from aifarm.cli.client import FarmClient
from aifarm.cli.config import config_dir, save_token
from aifarm.cli.handlers import build_registry, cmd_disable, cmd_enable, cmd_profile
from aifarm.cli.registry import Registry
from aifarm.cli.repl import Shell
from aifarm.cli.sanitize import plain
from aifarm.cli.sessions import create_session, export_session, remember
from aifarm.worker import Worker
from test_farm import _enable, _runner, _seeded
from aifarm.models.gateway import ScriptedModel


def _shell(store, tmp_path, monkeypatch) -> Shell:
    monkeypatch.setenv("AIFARM_CONFIG_DIR", str(tmp_path / "cfg"))
    settings = _seeded(store, tmp_path)
    app = create_app(settings, store)
    client = FarmClient("http://farm", settings.api_token, http=TestClient(app))
    shell = Shell(client, "local", interactive=False)
    shell.app = app
    shell.yes = True
    return shell


def test_control_text_is_not_executed():
    assert "\x1b" not in plain("ok\x1b]0;title\x07\x1b[31mred")
    assert plain("token super-secret", secrets=("super-secret",)) == "token ***"


def test_completion_filters_commands():
    registry = build_registry()
    assert isinstance(registry, Registry)
    assert {item.name for item in registry.matching("ag")} == {"agent", "agents"}
    restart = registry.get("restart")
    assert restart is not None and restart.available is False


def test_enable_and_disable_roundtrip_uses_the_api(store, tmp_path, monkeypatch):
    shell = _shell(store, tmp_path, monkeypatch)
    try:
        cmd_enable(shell, ["security-research"])
        enabled = next(agent for agent in shell.client.agents() if agent["name"] == "security-research")
        assert enabled["desired_state"] == "IDLE"
        assert enabled["actual_state"] == "STARTING"
        other = FarmClient("http://farm", shell.client.token, http=TestClient(shell.app))
        seen = next(agent for agent in other.agents() if agent["name"] == "security-research")
        assert seen["actual_state"] == "STARTING"
        cmd_disable(shell, ["security-research"])
        disabled = next(agent for agent in other.agents() if agent["name"] == "security-research")
        assert disabled["desired_state"] == "DISABLED"
        assert disabled["actual_state"] == "DISABLED"
    finally:
        shell.client.close()


def test_profile_is_not_applied_without_confirmation(store, tmp_path, monkeypatch):
    shell = _shell(store, tmp_path, monkeypatch)
    shell.yes = False
    shell.answers = ["n"]
    try:
        _enable(store, "security_research")
        cmd_profile(shell, ["standby"])
        agent = next(item for item in shell.client.agents() if item["type_key"] == "security_research")
        assert agent["desired_state"] == "IDLE"
    finally:
        shell.client.close()


def test_session_export_drops_the_token(tmp_path, monkeypatch):
    monkeypatch.setenv("AIFARM_CONFIG_DIR", str(tmp_path / "cfg"))
    row = create_session("local")
    remember(row, role="user", text="bearer super-secret", secrets=("super-secret",))
    exported = export_session(row, "json")
    assert "super-secret" not in exported
    path = config_dir() / "sessions.json"
    assert (path.stat().st_mode & 0o777) == 0o600


def test_credentials_file_is_private(tmp_path, monkeypatch):
    monkeypatch.setenv("AIFARM_CONFIG_DIR", str(tmp_path / "cfg"))
    save_token("local", "super-secret")
    path = config_dir() / "credentials.json"
    assert (path.stat().st_mode & 0o777) == 0o600
    assert json.loads(path.read_text(encoding="utf-8"))["local"] == "super-secret"


def test_consult_refuses_without_a_model(store, tmp_path, monkeypatch):
    shell = _shell(store, tmp_path, monkeypatch)
    try:
        shell.chat("What is running?")
        # No exception, and no fabricated assistant success is required.
        # The session stores the user text and the API returns 409.
        assert shell.session is not None
        roles = [item["role"] for item in shell.session["messages"]]
        assert roles == ["user"]
    finally:
        shell.client.close()


def test_worker_heartbeat_is_visible(store, tmp_path, monkeypatch):
    shell = _shell(store, tmp_path, monkeypatch)
    try:
        worker = Worker(store, _runner(store, ScriptedModel([]), tmp_path))
        worker.tick()
        text = shell.client.control().get("worker_heartbeat")
        assert text
        from aifarm.cli.handlers import cmd_doctor

        cmd_doctor(shell, [])
    finally:
        shell.client.close()


def test_version_flag(capsys):
    from aifarm.cli.main import main

    main(["--version"])
    assert "0.5.0" in capsys.readouterr().out


def test_help_flag(capsys):
    from aifarm.cli.main import main

    try:
        main(["--help"])
    except SystemExit as exc:
        assert exc.code == 0
    assert "aifarm" in capsys.readouterr().out

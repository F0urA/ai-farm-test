"""CLI entry: aifarm. python -m aifarm api|worker stays the server."""

from __future__ import annotations

import argparse
import sys
import time

from aifarm import __version__
from aifarm.cli.client import FarmClient
from aifarm.cli.config import Connection, active_connection, load_settings, save_settings, save_token
from aifarm.cli.repl import Shell, run_repl


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="aifarm", description="Terminal client for an AI Farm server.")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--yes", action="store_true", help="Confirm destructive prompts. Used by tests.")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("status")
    agents = sub.add_parser("agents")
    agents.add_argument("action", nargs="?", default="list")
    tasks = sub.add_parser("tasks")
    tasks.add_argument("action", nargs="?", default="list")
    profiles = sub.add_parser("profiles")
    profiles.add_argument("action", nargs="?", default="list")
    sub.add_parser("doctor")
    sub.add_parser("config")
    connect = sub.add_parser("connect")
    connect.add_argument("name", nargs="?", default="")
    connect.add_argument("--url", default="")
    connect.add_argument("--token", default="")
    chat = sub.add_parser("chat")
    chat.add_argument("--resume", default="")
    sub.add_parser("monitor")

    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return
    if args.command is None:
        shell = _shell(args)
        run_repl(shell)
        shell.client.close()
        return
    if args.command == "connect":
        _connect(args)
        return
    if args.command == "monitor":
        _monitor(args)
        return
    shell = _shell(args)
    try:
        if args.command == "status":
            shell.print_banner()
        elif args.command == "agents":
            from aifarm.cli.handlers import cmd_agents

            cmd_agents(shell, [])
        elif args.command == "tasks":
            from aifarm.cli.handlers import cmd_tasks

            cmd_tasks(shell, [])
        elif args.command == "profiles":
            from aifarm.cli.handlers import cmd_profiles

            cmd_profiles(shell, [])
        elif args.command == "doctor":
            from aifarm.cli.handlers import cmd_doctor

            cmd_doctor(shell, [])
        elif args.command == "config":
            from aifarm.cli.handlers import cmd_settings

            cmd_settings(shell, [])
        elif args.command == "chat":
            if args.resume:
                from aifarm.cli.sessions import get_session

                found = get_session(args.resume)
                if found is None:
                    shell.warn("No local session with that id.")
                    raise SystemExit(1)
                shell.session = found
            run_repl(shell)
    finally:
        shell.client.close()


def _shell(args) -> Shell:
    name, connection, token = active_connection()
    client = FarmClient(connection.url, token, timeout=connection.timeout, verify=connection.tls_verify)
    shell = Shell(client, name, interactive=sys.stdin.isatty())
    shell.debug = bool(getattr(args, "debug", False))
    shell.yes = bool(getattr(args, "yes", False))
    return shell


def _connect(args) -> None:
    name = args.name or "local"
    token = args.token
    if sys.stdin.isatty() and not token:
        from prompt_toolkit import prompt

        url = args.url or prompt("API URL [http://127.0.0.1:8080]: ").strip() or "http://127.0.0.1:8080"
        token = prompt("API token: ", is_password=True).strip()
        name = args.name or prompt("Connection name [local]: ").strip() or "local"
        language = prompt("Language en/ru [en]: ").strip() or "en"
        theme = prompt("Theme dark/light/minimal/monochrome [dark]: ").strip() or "dark"
        model = prompt("Dialogue model (optional): ").strip()
    else:
        url = args.url
        language, theme, model = "en", "dark", ""
    if not url or not token:
        raise SystemExit("aifarm connect needs --url and --token when stdin is not a terminal")
    settings = load_settings()
    settings.active = name
    settings.connections[name] = Connection(url=url)
    settings.language = language if language in {"en", "ru"} else "en"
    settings.theme = theme if theme in {"dark", "light", "minimal", "monochrome"} else "dark"
    settings.dialog_model = model
    save_settings(settings)
    where = save_token(name, token)
    print(f"Saved connection {name}. Token storage: {where}.")
    shell = _shell(argparse.Namespace(debug=False, yes=False))
    try:
        from aifarm.cli.handlers import cmd_doctor

        cmd_doctor(shell, [])
    finally:
        shell.client.close()


def _monitor(args) -> None:
    shell = _shell(args)
    shell.note("Monitor is read-only. Ctrl+C returns to the shell and does not stop the farm.")
    try:
        while True:
            shell._facts_at = 0
            shell.print_banner(narrow=True)
            from aifarm.cli.handlers import cmd_agents, cmd_tasks

            cmd_agents(shell, [])
            cmd_tasks(shell, [])
            time.sleep(3)
    except KeyboardInterrupt:
        shell.note("Monitor closed. The farm was not stopped.")
    finally:
        shell.client.close()


if __name__ == "__main__":
    main()

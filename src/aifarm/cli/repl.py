"""Interactive session. Closing it does not stop the API or the worker."""

from __future__ import annotations

import time
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown

from aifarm.cli.client import ApiError, FarmClient
from aifarm.cli.config import config_dir, load_settings, save_settings
from aifarm.cli.handlers import build_registry, dispatch
from aifarm.cli.render import banner, status_line
from aifarm.cli.sanitize import plain
from aifarm.cli.sessions import create_session, remember, remember_command


class Shell:
    def __init__(self, client: FarmClient, connection_name: str, *, console: Console | None = None, interactive: bool = True) -> None:
        self.client = client
        self.connection_name = connection_name
        self.console = console or Console(no_color=False)
        self.interactive = interactive
        self.registry = build_registry()
        self.language = "en"
        self.theme = "dark"
        self.dialog_model = ""
        self.context_agent = None
        self.session = None
        self.cache = {"agents": [], "tasks": [], "profiles": [], "models": []}
        self.events_cursor = ""
        self.yes = False
        self.debug = False
        self.answers: list[str] = []
        self.secrets = (client.token,)
        self._facts_at = 0.0
        self._facts: dict = {}
        self._apply_settings()
        self._apply_theme()

    def _apply_settings(self) -> None:
        settings = load_settings()
        self.language = settings.language or "en"
        self.theme = settings.theme or "dark"
        self.dialog_model = settings.dialog_model or ""

    def _apply_theme(self) -> None:
        no_color = self.theme in {"minimal", "monochrome"}
        self.console = Console(no_color=no_color, force_terminal=self.console.is_terminal, width=self.console.width)

    @property
    def narrow(self) -> bool:
        return self.console.width < 72

    def note(self, text: str) -> None:
        self.console.print(plain(text, secrets=self.secrets))

    def warn(self, text: str) -> None:
        self.console.print("! " + plain(text, secrets=self.secrets))

    def facts(self) -> dict:
        now = time.monotonic()
        if self._facts and now - self._facts_at < 3:
            return self._facts
        data = {
            "version": _version(),
            "backend": "offline",
            "backend_short": "offline",
            "worker": "unknown",
            "profile": "-",
            "agents": "-",
            "agents_short": "-",
            "tasks": "-",
            "tasks_short": "-",
            "model": self.dialog_model or "(unset)",
            "model_short": self.dialog_model or "-",
            "connection": self.connection_name,
            "kill": "unknown",
            "approvals": 0,
            "secrets": self.secrets,
        }
        try:
            health = self.client.health()
            control = self.client.control()
            agents = self.client.agents()
            tasks = self.client.tasks()
            pending_approvals = [item for item in self.client.approvals() if item.get("status") == "pending"]
        except ApiError as exc:
            data["backend"] = exc.detail
            self._facts = data
            self._facts_at = now
            return data
        active = [agent for agent in agents if agent.get("actual_state") not in {"DISABLED", None} and not agent.get("deleted_at")]
        running = [task for task in tasks if task.get("status") in {"running", "claimed"}]
        queued = [task for task in tasks if task.get("status") == "pending"]
        data.update(
            {
                "version": str(health.get("version") or data["version"]),
                "backend": f"Connected ({health.get('status')})",
                "backend_short": "connected",
                "worker": _worker(control.get("worker_heartbeat")),
                "profile": str(control.get("orchestration_mode") or "-"),
                "agents": f"{len(active)} active / {len(agents)} total",
                "agents_short": f"{len(active)}/{len(agents)}",
                "tasks": f"{len(running)} running / {len(queued)} queued",
                "tasks_short": str(len(running)),
                "kill": "ON" if control.get("kill_switch") else "off",
                "approvals": len(pending_approvals),
            }
        )
        dialogue = control.get("dialogue") or {}
        if not self.dialog_model:
            data["model"] = str(dialogue.get("model") or "(not configured)")
            data["model_short"] = data["model"]
        self._facts = data
        self._facts_at = now
        return data

    def print_banner(self, *, narrow: bool | None = None) -> None:
        banner(self.console, self.facts(), narrow=self.narrow if narrow is None else narrow)

    def toolbar(self) -> str:
        text = status_line(self.facts())
        if self.narrow:
            return text[: max(self.console.width, 20)]
        return text

    def prompt_text(self) -> str:
        if self.context_agent:
            return f"{self.context_agent.get('name')} > "
        return "farm > "

    def refresh_cache(self) -> None:
        try:
            agents = self.client.agents()
            tasks = self.client.tasks()
            profiles = [item.get("name", "") for item in self.client.profiles()]
        except ApiError:
            return
        models = sorted({agent.get("model", "") for agent in agents if agent.get("model")})
        self.cache = {"agents": agents, "tasks": tasks, "profiles": profiles, "models": models}
        self._facts_at = 0

    def confirm(self, prompt: str) -> bool:
        if self.yes:
            return True
        if self.answers:
            return self.answers.pop(0).lower() in {"y", "yes", "stop"}
        from prompt_toolkit import prompt as ask

        answer = ask(prompt + " [y/N] ")
        return answer.strip().lower() in {"y", "yes"}

    def ask(self, label: str, default: str = "") -> str:
        if self.answers:
            return self.answers.pop(0)
        from prompt_toolkit import prompt as ask

        return ask(f"{label}: ", default=default).strip()

    def ask_secret(self, label: str) -> str:
        if self.answers:
            return self.answers.pop(0)
        from prompt_toolkit import prompt as ask

        return ask(f"{label}: ", is_password=True).strip()

    def save_dialog_model(self) -> None:
        settings = load_settings()
        settings.dialog_model = self.dialog_model
        save_settings(settings)

    def chat(self, text: str) -> None:
        if self.session is None:
            self.session = create_session(self.connection_name)
        remember(self.session, role="user", text=text, secrets=self.secrets)
        messages = [
            {"role": item["role"], "content": item["content"]}
            for item in self.session.get("messages") or []
            if item.get("role") in {"user", "assistant"}
        ]
        messages = messages[-8:]
        parts: list[str] = []
        meta: dict = {}
        try:
            for event in self.client.consult_events(messages, self.dialog_model or None):
                if event.get("error"):
                    self.warn(str(event["error"]))
                    return
                if event.get("delta"):
                    piece = plain(event["delta"], secrets=self.secrets)
                    parts.append(piece)
                    self.console.print(piece, end="")
                    continue
                if event.get("done"):
                    meta = event
                    if not parts and event.get("text"):
                        parts.append(plain(event["text"], secrets=self.secrets))
                        self.console.print(Markdown(parts[-1]))
                    else:
                        self.console.print()
        except KeyboardInterrupt:
            self.console.print()
            self.note(
                "Wait cancelled. The provider call may continue until its timeout. "
                "The worker was not stopped and the kill switch was not turned on."
            )
            return
        except ApiError as exc:
            self.warn(exc.detail if exc.status else f"{exc.detail}. The CLI is still open.")
            return
        rendered = "".join(parts)
        cost = meta.get("cost_micro")
        streamed = meta.get("streamed")
        self.note(
            f"model={meta.get('model')} tokens={meta.get('prompt_tokens')}+{meta.get('completion_tokens')} "
            f"cost={cost if cost is not None else 'unknown'} streamed={bool(streamed)}"
        )
        if rendered:
            remember(self.session, role="assistant", text=rendered, secrets=self.secrets)


def run_repl(shell: Shell) -> None:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import Completer, Completion
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.key_binding import KeyBindings

    class FarmCompleter(Completer):
        def get_completions(self, document, complete_event):
            text = document.text_before_cursor
            if not text.startswith("/"):
                return
            if " " not in text:
                for spec in shell.registry.matching(text[1:]):
                    yield Completion("/" + spec.name, start_position=-len(text), display_meta="no" if not spec.available else "")
                return
            command = text.split()[0][1:]
            word = "" if text.endswith(" ") else text.split()[-1]
            options = _options(shell, command)
            for option in options:
                if str(option).startswith(word):
                    yield Completion(str(option), start_position=-len(word))

    bindings = KeyBindings()

    @bindings.add("escape", "enter")
    def _newline(event) -> None:
        event.current_buffer.insert_text("\n")

    @bindings.add("c-c")
    def _cancel(event) -> None:
        event.current_buffer.reset()
        shell.note("Input cancelled. The farm was not stopped.")

    history = FileHistory(str(config_dir() / "history"))
    session = PromptSession(
        history=history,
        completer=FarmCompleter(),
        key_bindings=bindings,
        bottom_toolbar=shell.toolbar,
        multiline=False,
    )
    shell.print_banner()
    shell.refresh_cache()
    while True:
        try:
            text = session.prompt(shell.prompt_text())
        except KeyboardInterrupt:
            shell.note("Input cancelled. The farm was not stopped.")
            continue
        except EOFError:
            shell.note("CLI closed. Backend, worker, and tasks keep running.")
            return
        if not str(text).strip():
            continue
        if shell.session is not None:
            remember_command(shell.session, str(text), shell.secrets)
        if str(text).lstrip().startswith("/"):
            if not dispatch(shell, str(text)):
                return
            continue
        shell.chat(str(text))


def _options(shell: Shell, command: str) -> list[str]:
    if command in {"enable", "disable", "pause", "resume", "delete", "clone", "agent"}:
        return [agent.get("name", "") for agent in shell.cache.get("agents", [])]
    if command in {"task", "cancel"}:
        return [str(task.get("id", ""))[:8] for task in shell.cache.get("tasks", [])]
    if command == "profile":
        return list(shell.cache.get("profiles") or [])
    if command == "model":
        return list(shell.cache.get("models") or [])
    if command == "tasks":
        return ["pending", "running", "succeeded", "failed", "paused", "cancelled", "interrupted"]
    if command == "session":
        from aifarm.cli.sessions import list_sessions

        return [item.get("id", "") for item in list_sessions()]
    return []


def _version() -> str:
    from aifarm import __version__

    return __version__


def _worker(heartbeat) -> str:
    from aifarm.cli.handlers import _worker_text

    return _worker_text(heartbeat)

"""Interactive session. Closing it does not stop the API or the worker."""

from __future__ import annotations

import time

from rich.console import Console
from rich.markdown import Markdown

from aifarm.cli.client import ApiError, FarmClient
from aifarm.cli.config import load_settings, save_settings
from aifarm.cli.handlers import build_registry
from aifarm.cli.render import banner
from aifarm.cli.sanitize import plain
from aifarm.cli.sessions import create_session, remember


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
        self.no_color = False
        self._app = None
        self._screen = None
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
        self.no_color = self.theme in {"minimal", "monochrome"}
        self.console = Console(no_color=self.no_color, force_terminal=self.console.is_terminal)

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

    def cached_facts(self) -> dict:
        if self._facts:
            return self._facts
        return {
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
        }

    def print_banner(self, *, narrow: bool | None = None) -> None:
        banner(self.console, self.facts(), narrow=self.narrow if narrow is None else narrow)

    def prompt_text(self) -> str:
        if self.context_agent:
            name = str(self.context_agent.get("name") or "agent")
            if len(name) > 16:
                name = name[:15] + "…"
            return f"{name} > "
        return "> "

    def paint(self) -> None:
        screen = getattr(self, "_screen", None)
        if screen is not None:
            screen.paint()

    def _outside(self, func):
        app = getattr(self, "_app", None)
        if app is None or not getattr(app, "_is_running", False):
            return func()
        app.renderer.erase(leave_alternate_screen=True)
        try:
            return func()
        finally:
            app.invalidate()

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
        def _ask() -> bool:
            from prompt_toolkit import prompt as ask

            answer = ask(prompt + " [y/N] ")
            return answer.strip().lower() in {"y", "yes"}

        return bool(self._outside(_ask))

    def ask(self, label: str, default: str = "") -> str:
        if self.answers:
            return self.answers.pop(0)
        def _ask() -> str:
            from prompt_toolkit import prompt as ask

            return ask(f"{label}: ", default=default).strip()

        return str(self._outside(_ask))

    def ask_secret(self, label: str) -> str:
        if self.answers:
            return self.answers.pop(0)
        def _ask() -> str:
            from prompt_toolkit import prompt as ask

            return ask(f"{label}: ", is_password=True).strip()

        return str(self._outside(_ask))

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
        if self._app is not None:
            self.note("Asking the orchestrator.")
            self.paint()
        try:
            result = self.client.lead(messages, self.dialog_model or None)
        except KeyboardInterrupt:
            self.note(
                "Wait cancelled. The provider call may continue until its timeout. "
                "The worker was not stopped and the kill switch was not turned on."
            )
            return
        except ApiError as exc:
            self.warn(exc.detail if exc.status else f"{exc.detail}. The CLI is still open.")
            return
        say = plain(result.get("say") or "", secrets=self.secrets)
        if say:
            self.console.print(Markdown(say))
        for row in result.get("assignments") or []:
            if row.get("ok"):
                self.note(
                    f"Assigned {row.get('task_type')} on {row.get('service')} "
                    f"to {row.get('agent') or 'the queue'} task {row.get('task_id')}"
                )
            else:
                self.warn(f"Not assigned: {row.get('error')}")
        cost = result.get("cost_micro")
        self.note(
            f"lead model={result.get('model')} tokens={result.get('prompt_tokens')}+{result.get('completion_tokens')} "
            f"cost={cost if cost is not None else 'unknown'} streamed=false"
        )
        if say:
            remember(self.session, role="assistant", text=say, secrets=self.secrets)


def run_repl(shell: Shell) -> None:
    from aifarm.cli.screen import FarmScreen

    previous = shell.console
    screen = FarmScreen(shell)
    shell.console = screen.console
    shell._screen = screen
    try:
        shell.refresh_cache()
        screen.run()
    finally:
        shell.console = previous
        shell._screen = None
        shell._app = None
    previous.print("CLI closed. Backend, worker, and tasks keep running.", markup=False, highlight=False)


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

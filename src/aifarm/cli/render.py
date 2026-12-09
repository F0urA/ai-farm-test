"""Startup screen and tables. Color is never the only status signal."""

from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from aifarm.cli.sanitize import plain

LOGO = r"""
    _    ___   _____
   / \  |_ _| |  ___|_ _ _ __ _ __ ___
  / _ \  | |  | |_ / _` | '__| '_ ` _ \
 / ___ \ | |  |  _| (_| | |  | | | | | |
/_/   \_\___| |_|  \__,_|_|  |_| |_| |_|
""".strip("\n")


def banner(console: Console, facts: dict, *, narrow: bool) -> None:
    secrets = tuple(facts.get("secrets") or ())
    if narrow:
        console.print(plain(f"AI FARM {facts.get('version', '')}  {facts.get('backend', '')}", secrets=secrets))
        console.print(plain(
            f"profile={facts.get('profile', '-')} agents={facts.get('agents', '-')} tasks={facts.get('tasks', '-')}",
            secrets=secrets,
        ))
        console.print("Type /help. Prompt is farm>, or the selected agent name.")
        return
    body = "\n".join(
        [
            LOGO,
            "",
            "AI FARM",
            "Multi-Agent Management Platform",
            f"Version: {facts.get('version', '-')}",
            "",
            f"Backend: {facts.get('backend', '-')}",
            f"Worker: {facts.get('worker', '-')}",
            f"Profile: {facts.get('profile', '-')}",
            f"Agents: {facts.get('agents', '-')}",
            f"Tasks: {facts.get('tasks', '-')}",
            f"Dialogue model: {facts.get('model', '-')}",
            f"Connection: {facts.get('connection', '-')}",
            "",
            "Type /help to view commands.",
        ]
    )
    console.print(Panel(plain(body, secrets=secrets), title="AI Farm", border_style="cyan"))


def status_line(facts: dict) -> str:
    parts = [
        str(facts.get("backend_short", "offline")),
        f"agents {facts.get('agents_short', '-')}",
        f"tasks {facts.get('tasks_short', '-')}",
        f"profile {facts.get('profile', '-')}",
        f"kill {facts.get('kill', 'off')}",
        f"model {facts.get('model_short', '-')}",
    ]
    if facts.get("approvals"):
        parts.append(f"approvals {facts['approvals']}")
    return " | ".join(parts)


def table(title: str, columns: list[str], rows: list[list[object]], *, secrets: tuple[str, ...] = ()) -> Table:
    grid = Table(title=title, show_lines=False)
    for column in columns:
        grid.add_column(column)
    for row in rows:
        grid.add_row(*[plain(cell, secrets=secrets) for cell in row])
    return grid


def money(value) -> str:
    if value is None:
        return "unknown"
    return str(value)

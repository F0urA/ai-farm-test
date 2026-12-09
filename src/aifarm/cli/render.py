"""Startup screen and tables. Every line is built for the current width."""

from __future__ import annotations

from rich.console import Console
from rich.table import Table

from aifarm.cli.sanitize import plain

WELCOME_COMMANDS = (
    ("/status", "farm, worker, profile"),
    ("/agents", "workers"),
    ("/tasks", "queue"),
    ("/model", "dialogue model"),
    ("/help", "all commands"),
)


def banner(console: Console, facts: dict, *, narrow: bool) -> None:
    """One-shot status. The interactive screen draws its own welcome."""

    del narrow
    console.print(status_report(facts), markup=False, highlight=False)


def status_report(facts: dict) -> str:
    secrets = tuple(facts.get("secrets") or ())
    lines = [
        f"aifarm {facts.get('version', '')}".rstrip(),
        str(facts.get("backend") or ""),
        f"worker: {facts.get('worker', '-')}",
        f"profile: {facts.get('profile', '-')}",
        f"agents: {facts.get('agents', '-')}",
        f"tasks: {facts.get('tasks', '-')}",
        f"model: {facts.get('model', '-')}",
        f"connection: {facts.get('connection', '-')}",
        f"kill: {facts.get('kill', '-')}",
    ]
    if facts.get("approvals"):
        lines.append(f"approvals: {facts['approvals']}")
    return plain("\n".join(lines), secrets=secrets)


def welcome_lines(width: int, height: int, facts: dict, commands: tuple[tuple[str, str], ...] = WELCOME_COMMANDS) -> list[list[tuple[str, str]]]:
    """Lines for the empty screen. The result is exactly `height` lines, each fits `width`."""

    width = max(int(width), 1)
    height = max(int(height), 1)
    safe = max(width - 1, 1)
    body = _welcome_body(safe, facts, commands)
    block = body
    if safe >= 60 and height >= 16 and len(body) + 2 <= height:
        inner = min(64, safe - 2)
        content = max(inner - 2, 1)
        fitted = _welcome_body(content, facts, commands)
        if len(fitted) + 2 <= height:
            block = _center(_box(fitted, inner), safe)
    if len(block) > height:
        block = _shrink(block, height)
    top = max(0, (height - len(block)) // 3)
    if top + len(block) > height:
        top = max(0, height - len(block))
    lines = [[] for _ in range(top)] + block
    lines = lines[:height]
    while len(lines) < height:
        lines.append([])
    return [_clip(line, safe) for line in lines]


def status_fragments(width: int, facts: dict, *, show_model: bool) -> list[tuple[str, str]]:
    """One footer line. Parts fall off the end before the line overflows."""

    width = max(int(width) - 1, 1)
    items = [
        ("class:warn" if str(facts.get("backend_short")) == "offline" else "class:status", str(facts.get("backend_short") or "offline")),
        ("class:status", f"agents {facts.get('agents_short', '-')}"),
        ("class:warn" if str(facts.get("kill")) == "ON" else "class:status", f"kill {facts.get('kill', 'off')}"),
        ("class:status", f"tasks {facts.get('tasks_short', '-')}"),
    ]
    if facts.get("approvals"):
        items.append(("class:warn", f"approvals {facts['approvals']}"))
    items.append(("class:status", str(facts.get("profile") or "-")))
    right = str(facts.get("model_short") or "") if show_model else ""
    while items:
        left = _join(items)
        if right and _length(left) + 2 + len(right) <= width:
            gap = width - _length(left) - len(right)
            return left + [("class:status", " " * gap), ("class:dim", right)]
        if not right and _length(left) <= width:
            return left
        if len(items) == 1:
            break
        items.pop()
    only = items[0] if items else ("class:status", "")
    if right and width > len(right) + 4:
        room = width - len(right) - 1
        text = only[1][:room]
        gap = width - len(text) - len(right)
        return [(only[0], text), ("class:status", " " * gap), ("class:dim", right)]
    return [(only[0], only[1][:width])]


def side_width(columns: int, model: str) -> int:
    """Room for the model at the right of the input. Zero when the terminal is narrow."""

    text = str(model or "").strip()
    if columns < 72 or not text:
        return 0
    return min(max(len(text) + 1, 8), 28)


def wrap_text(text: str, width: int) -> list[str]:
    width = max(int(width), 1)
    lines: list[str] = []
    for raw in str(text).splitlines() or [""]:
        if raw == "":
            lines.append("")
            continue
        while len(raw) > width:
            cut = raw.rfind(" ", 0, width + 1)
            if cut <= 0:
                lines.append(raw[:width])
                raw = raw[width:]
            else:
                lines.append(raw[:cut])
                raw = raw[cut + 1 :]
        lines.append(raw)
    return lines or [""]


def table(title: str, columns: list[str], rows: list[list[object]], *, secrets: tuple[str, ...] = ()) -> Table:
    grid = Table(title=title, show_lines=False, expand=True)
    for column in columns:
        grid.add_column(column, overflow="fold")
    for row in rows:
        grid.add_row(*[plain(cell, secrets=secrets) for cell in row])
    return grid


def money(value) -> str:
    if value is None:
        return "unknown"
    return str(value)


def _welcome_body(width: int, facts: dict, commands: tuple[tuple[str, str], ...]) -> list[list[tuple[str, str]]]:
    width = max(width, 1)
    version = str(facts.get("version") or "")
    title = _spread("aifarm", version, width)
    intro = (
        "Give the orchestrator a task.",
        "It splits the work and assigns the workers.",
    )
    lines: list[list[tuple[str, str]]] = [
        [("class:title", title)],
        [],
    ]
    for sentence in intro:
        lines.extend([[("class:text", line)] for line in wrap_text(sentence, width)])
    lines.append([])
    label_width = min(max((len(name) for name, _ in commands), default=0), max(width // 3, 1))
    for name, desc in commands:
        label = name[:label_width].ljust(label_width)
        room = width - label_width - 2
        shown = desc if room >= len(desc) else desc[:room]
        if room < 1:
            lines.append([("class:accent", name[:width])])
        else:
            lines.append([("class:accent", label), ("class:dim", "  " + shown)])
    summary = _summary(facts, width)
    if summary:
        lines.append([])
        lines.append([("class:dim", summary)])
    keys = "enter sends · alt-enter adds a line · tab completes"
    if len(keys) <= width:
        lines.append([])
        lines.append([("class:dim", keys)])
    return lines


def _summary(facts: dict, width: int) -> str:
    parts = [
        str(facts.get("backend_short") or "offline"),
        f"agents {facts.get('agents_short', '-')}",
        f"kill {facts.get('kill', 'off')}",
        str(facts.get("model_short") or "").strip(),
    ]
    parts = [part for part in parts if part and part != "-"]
    while parts and len(" · ".join(parts)) > width:
        parts.pop()
    if not parts:
        return str(facts.get("backend_short") or "")[:width]
    return " · ".join(parts)


def _spread(left: str, right: str, width: int) -> str:
    if width <= len(left):
        return left[:width]
    if not right or len(left) + 1 + len(right) > width:
        return left[:width]
    return left + " " * (width - len(left) - len(right)) + right


def _box(inner: list[list[tuple[str, str]]], inner_width: int) -> list[list[tuple[str, str]]]:
    bar = "─" * inner_width
    framed = [[("class:frame", "┌" + bar + "┐")]]
    for line in inner:
        text = "".join(piece for _, piece in line)
        pad = max(0, inner_width - 2 - len(text))
        framed.append([("class:frame", "│"), ("", " "), *line, ("", " " * pad), ("", " "), ("class:frame", "│")])
    framed.append([("class:frame", "└" + bar + "┘")])
    return framed


def _center(lines: list[list[tuple[str, str]]], width: int) -> list[list[tuple[str, str]]]:
    centered = []
    for line in lines:
        pad = max(0, (width - _length(line)) // 2)
        centered.append([("", " " * pad), *line] if pad else line)
    return centered


def _shrink(lines: list[list[tuple[str, str]]], height: int) -> list[list[tuple[str, str]]]:
    kept = list(lines)
    for predicate in (
        lambda line: _length(line) == 0,
        lambda line: any(piece == "enter sends · alt-enter adds a line · tab completes" for _, piece in line),
        lambda line: any(piece.startswith("Give the orchestrator") or piece.startswith("It splits the work") for _, piece in line),
    ):
        if len(kept) <= height:
            break
        kept = [line for line in kept if not predicate(line)] or kept
    return kept[:height]


def _join(items: list[tuple[str, str]]) -> list[tuple[str, str]]:
    line: list[tuple[str, str]] = []
    for index, item in enumerate(items):
        if index:
            line.append(("class:status", " · "))
        line.append(item)
    return line


def _clip(line: list[tuple[str, str]], width: int) -> list[tuple[str, str]]:
    if width <= 0:
        return []
    out: list[tuple[str, str]] = []
    used = 0
    for style, text in line:
        if used >= width:
            break
        if used + len(text) <= width:
            out.append((style, text))
            used += len(text)
            continue
        out.append((style, text[: width - used]))
        break
    return out


def _length(line: list[tuple[str, str]]) -> int:
    return sum(len(text) for _, text in line)

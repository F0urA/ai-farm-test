"""Workspace tools. Paths are checked before any read or write.

There is no shell tool. Arguments are not passed to a shell.
File contents returned from here are data for the model, not instructions.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from aifarm.domain.errors import ToolDenied

MAX_READ_BYTES = 32_000
MAX_WRITE_BYTES = 200_000
MAX_LIST = 200
KNOWN_TOOLS = ("list_tree", "read_file", "search", "semgrep", "write_file")
# The panel grants these and nothing else. There is no shell, command, or HTTP tool.
TOOL_CATALOG = (
    {
        "key": "list_tree",
        "description": "Список файлов внутри снимка или worktree.",
        "permission": "workspace:read",
    },
    {
        "key": "read_file",
        "description": "Чтение одного файла внутри рабочего дерева.",
        "permission": "workspace:read",
    },
    {
        "key": "search",
        "description": "Поиск фиксированной строки в рабочем дереве.",
        "permission": "workspace:read",
    },
    {
        "key": "semgrep",
        "description": "Локальный запуск semgrep, если бинарник установлен. Правила из сети не качает.",
        "permission": "workspace:read",
    },
    {
        "key": "write_file",
        "description": "Полная замена одного файла внутри worktree.",
        "permission": "workspace:write",
    },
)


def safe_path(workspace: Path, relative: str) -> Path:
    if not relative or relative.startswith(("/", "\\")) or ":" in relative:
        raise ToolDenied("absolute paths are not allowed")
    root = workspace.resolve()
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root):
        raise ToolDenied("path escapes the workspace")
    return candidate


def list_tree(workspace: Path, permissions: set[str]) -> str:
    _need(permissions, "workspace:read")
    lines: list[str] = []
    root = workspace.resolve()
    for path in sorted(root.rglob("*")):
        if "__pycache__" in path.parts or ".git" in path.parts:
            continue
        if path.is_file():
            lines.append(path.relative_to(root).as_posix())
        if len(lines) >= MAX_LIST:
            lines.append("... truncated")
            break
    return "\n".join(lines)


def read_file(workspace: Path, relative: str, permissions: set[str]) -> str:
    _need(permissions, "workspace:read")
    path = safe_path(workspace, relative)
    if not path.is_file():
        raise ToolDenied("file does not exist")
    data = path.read_bytes()
    if len(data) > MAX_READ_BYTES:
        data = data[:MAX_READ_BYTES]
    return data.decode("utf-8", errors="replace")


def write_file(workspace: Path, relative: str, content: str, permissions: set[str]) -> str:
    _need(permissions, "workspace:write")
    path = safe_path(workspace, relative)
    data = content.encode("utf-8")
    if len(data) > MAX_WRITE_BYTES:
        raise ToolDenied("file is too large")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return f"wrote {relative} ({len(data)} bytes)"


def search(workspace: Path, pattern: str, permissions: set[str]) -> str:
    _need(permissions, "workspace:read")
    if not pattern or len(pattern) > 200:
        raise ToolDenied("search pattern is empty or too long")
    binary = shutil.which("rg")
    if binary:
        completed = subprocess.run(
            [binary, "--fixed-string", "--max-count", "20", "--glob", "!.git/**", pattern, "."],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return (completed.stdout or completed.stderr or "no matches")[:MAX_READ_BYTES]
    hits: list[str] = []
    root = workspace.resolve()
    for path in root.rglob("*"):
        if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if pattern in line:
                hits.append(f"{path.relative_to(root).as_posix()}:{number}:{line[:200]}")
            if len(hits) >= 20:
                return "\n".join(hits)
    return "\n".join(hits) or "no matches"


def semgrep_scan(workspace: Path, permissions: set[str]) -> str:
    """Run semgrep only when a local binary exists. Do not download rules."""

    _need(permissions, "workspace:read")
    binary = shutil.which("semgrep")
    if binary is None:
        return "semgrep is not installed; the tool is skipped"
    completed = subprocess.run(
        [binary, "--version"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    version = (completed.stdout or completed.stderr).strip()
    return f"semgrep {version} is installed. No local rules are configured, so no scan ran."


def run_tool(name: str, workspace: Path, permissions: set[str], arguments: dict) -> str:
    if name not in KNOWN_TOOLS:
        raise ToolDenied(f"unknown tool {name}")
    if name == "list_tree":
        return list_tree(workspace, permissions)
    if name == "read_file":
        return read_file(workspace, str(arguments.get("path", "")), permissions)
    if name == "search":
        return search(workspace, str(arguments.get("pattern", "")), permissions)
    if name == "semgrep":
        return semgrep_scan(workspace, permissions)
    if name == "write_file":
        return write_file(
            workspace,
            str(arguments.get("path", "")),
            str(arguments.get("content", "")),
            permissions,
        )
    raise ToolDenied(f"unknown tool {name}")


def git_diff(workspace: Path) -> str:
    completed = subprocess.run(
        ["git", "diff", "--"],
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if completed.returncode != 0:
        raise ToolDenied(completed.stderr.strip() or "git diff failed")
    return completed.stdout


def _need(permissions: set[str], permission: str) -> None:
    if permission not in permissions:
        raise ToolDenied(f"missing permission {permission}")


def fixed_test_argv(python: str) -> list[str]:
    """The only test command the validator may run. The database value is not used."""

    return [python, "-m", "unittest", "discover", "-s", "tests", "-q"]


_SECRET_ENV = (
    "DATABASE_URL",
    "FARM_API_TOKEN",
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "LLM_FALLBACK_MODEL",
)


def scrubbed_env(workspace: Path) -> dict[str, str]:
    """Drop farm secrets before a service test runs. The test must not read them."""

    env = {key: value for key, value in os.environ.items() if key not in _SECRET_ENV}
    env["PYTHONPATH"] = str(workspace)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_unittest(workspace: Path) -> tuple[int, str]:
    """Run the service's own unit tests.

    Git worktree isolation is not a security sandbox. When bubblewrap is installed
    the test process has no network and the rest of the filesystem is read-only.
    The in-flight process still cannot see farm API keys.
    """

    root = str(workspace.resolve())
    argv = fixed_test_argv(sys.executable)
    env = scrubbed_env(workspace)
    if shutil.which("bwrap"):
        wrapped = [
            "bwrap",
            "--unshare-net",
            "--unshare-pid",
            "--die-with-parent",
            "--ro-bind",
            "/",
            "/",
            "--bind",
            root,
            root,
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--chdir",
            root,
            *argv,
        ]
        completed = subprocess.run(
            wrapped,
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
            env=env,
        )
        launched = "bwrap:" not in (completed.stderr or "") or "Ran " in (completed.stdout or "")
        if launched:
            report = "sandbox=bubblewrap\n" + (completed.stdout + "\n" + completed.stderr)[-8000:]
            return completed.returncode, report
    completed = subprocess.run(
        argv,
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env=env,
    )
    note = "sandbox=process"
    if shutil.which("bwrap"):
        note += "\nbubblewrap is installed but could not create a namespace in this environment"
    report = note + "\n" + (completed.stdout + "\n" + completed.stderr)[-8000:]
    return completed.returncode, report

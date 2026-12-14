"""One isolated box per task workspace.

Docker runs a fixed Python module with the workspace mounted and the network
off. There is no shell in the command. Without Docker, the same actions run
in-process through the existing path checks. The model key never enters the box.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from aifarm.domain.errors import ToolDenied
from aifarm.tools.sandbox import run_tool, run_unittest

_SECRET_ENV = {
    "DATABASE_URL",
    "FARM_API_TOKEN",
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "LLM_FALLBACK_MODEL",
}


class LocalBox:
    """In-process tools. Unittest still drops farm secrets and uses bubblewrap when it is installed."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace

    def run_tool(self, name: str, permissions: set[str], arguments: dict) -> str:
        return run_tool(name, self.workspace, permissions, arguments)

    def run_unittest(self) -> tuple[int, str]:
        return run_unittest(self.workspace)

    def close(self) -> None:
        return None


class DockerBox:
    """Each action is one `docker run --rm`. The container exits with the action."""

    def __init__(self, workspace: Path, image: str | None = None) -> None:
        self.workspace = Path(workspace)
        self.image = image or os.environ.get("AIFARM_BOX_IMAGE", "aifarm:local")

    def run_tool(self, name: str, permissions: set[str], arguments: dict) -> str:
        payload = {
            "action": "tool",
            "name": name,
            "permissions": sorted(permissions),
            "arguments": arguments,
        }
        result = self._invoke(payload)
        text = result.get("text")
        if not isinstance(text, str):
            raise ToolDenied("box returned no tool text")
        return text

    def run_unittest(self) -> tuple[int, str]:
        result = self._invoke({"action": "unittest"})
        return int(result.get("code", 1)), str(result.get("report") or "")

    def close(self) -> None:
        return None

    def _invoke(self, payload: dict) -> dict:
        argv = docker_argv(self.image, self.workspace)
        completed = subprocess.run(
            argv,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
            env=_cli_env(),
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "box command failed").strip()
            raise ToolDenied(detail[:500])
        try:
            result = json.loads(completed.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise ToolDenied("box returned invalid JSON") from exc
        if not isinstance(result, dict):
            raise ToolDenied("box returned invalid JSON")
        return result


def choose_box(workspace: Path):
    """Docker when the worker host has the client. Otherwise the in-process box."""

    if shutil.which("docker"):
        return DockerBox(workspace)
    return LocalBox(workspace)


def docker_argv(image: str, workspace: Path) -> list[str]:
    """Argv for one box action. Tool arguments are stdin JSON, not shell text."""

    root = str(Path(workspace).resolve())
    if "," in root or "\n" in root:
        raise ToolDenied("workspace path cannot be mounted")
    if not image or any(char.isspace() for char in image):
        raise ToolDenied("box image name is empty")
    return [
        "docker",
        "run",
        "--rm",
        "-i",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "64",
        "--memory",
        "512m",
        "--mount",
        f"type=bind,src={root},dst=/workspace",
        "--workdir",
        "/workspace",
        "--tmpfs",
        "/tmp",
        "-e",
        "PYTHONDONTWRITEBYTECODE=1",
        image,
        "python",
        "-m",
        "aifarm.runtime.box_main",
    ]


def _cli_env() -> dict[str, str]:
    """Environment for the docker client. Farm secrets stay out. The container only receives the -e flag above."""

    return {key: value for key, value in os.environ.items() if key not in _SECRET_ENV}

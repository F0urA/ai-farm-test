"""Process inside the worker container. One JSON action on stdin, JSON on stdout.

The command line is fixed. This module does not start a shell.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from aifarm.domain.errors import ToolDenied
from aifarm.tools.sandbox import run_tool, run_unittest


def perform(workspace: Path, payload: dict) -> dict:
    action = str(payload.get("action") or "")
    if action == "unittest":
        code, report = run_unittest(workspace)
        return {"code": code, "report": report}
    if action == "tool":
        name = str(payload.get("name") or "")
        permissions = {str(item) for item in (payload.get("permissions") or [])}
        arguments = payload.get("arguments") if isinstance(payload.get("arguments"), dict) else {}
        text = run_tool(name, workspace, permissions, arguments)
        return {"text": text}
    raise ToolDenied("unsupported box action")


def main() -> None:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        raise SystemExit("box stdin is not JSON")
    if not isinstance(payload, dict):
        raise SystemExit("box stdin is not an object")
    try:
        result = perform(Path("/workspace"), payload)
    except ToolDenied as exc:
        raise SystemExit(str(exc)) from exc
    json.dump(result, sys.stdout)


if __name__ == "__main__":
    main()

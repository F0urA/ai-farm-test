"""Worker assignment text and the operator's allowed model list.

The role prompt and the task-card text are copied in full. The orchestrator
may add a goal after them. It cannot delete either operator text.
"""

from __future__ import annotations

PROMPT_FLAG = "orchestrator_prompt"
TASK_FLAG = "operator_task_prompt"
ALLOWED_FLAG = "allowed_connections"
ORCH_CONN_FLAG = "orchestrator_connection_id"
AGENT_CONN_FLAG = "agent_connections"


def compose_assignment(
    role_prompt: str,
    operator_prompt: str,
    orchestrator_goal: str,
    skill_bodies: list[str] | None = None,
) -> str:
    """Role text, then the task card, then the orchestrator goal."""

    from aifarm.runtime.runner import system_content

    role = system_content(role_prompt or "", list(skill_bodies or []))
    card = "" if operator_prompt is None else str(operator_prompt)
    goal = "" if orchestrator_goal is None else str(orchestrator_goal)
    return f"{role}\n\nТекст карточки задачи:\n{card}\n\nЦель оркестратора:\n{goal}"


def output_accepted(task_type: str, output: dict) -> bool:
    """The worker result has the fields the task type requires."""

    if not isinstance(output, dict):
        return False
    if task_type == "research_service":
        finding = output.get("finding")
        if not isinstance(finding, dict):
            return False
        return all(str(finding.get(key) or "").strip() for key in ("status", "location", "root_cause"))
    if task_type == "prepare_patch":
        return bool(str(output.get("worktree") or "").strip())
    if task_type == "validate_patch":
        return output.get("passed") is True
    return True


def allowed_connection_ids(store) -> list[str]:
    raw = store.get_flag(ALLOWED_FLAG)
    if not isinstance(raw, list):
        return []
    seen: list[str] = []
    for item in raw:
        text = str(item or "").strip()
        if text and text not in seen:
            seen.append(text)
    return seen


def pick_connection(allowed: list[str], requested: str) -> tuple[str, str | None]:
    """Choose a connection from the operator's list.

    A name outside the list is rejected. An empty name uses the first allowed
    connection. An empty list and an empty name leave the task unbound.
    """

    requested = str(requested or "").strip()
    if requested:
        if requested not in allowed:
            return "", "connection is not allowed"
        return requested, None
    if allowed:
        return allowed[0], None
    return "", None


def orchestrator_view(store) -> dict:
    prompt = store.get_flag(PROMPT_FLAG)
    task_prompt = store.get_flag(TASK_FLAG)
    model_connection_id = store.get_flag(ORCH_CONN_FLAG)
    mapping = store.get_flag(AGENT_CONN_FLAG)
    return {
        "prompt": prompt if isinstance(prompt, str) else "",
        "task_prompt": task_prompt if isinstance(task_prompt, str) else "",
        "connection_ids": allowed_connection_ids(store),
        "model_connection_id": model_connection_id if isinstance(model_connection_id, str) else "",
        "agent_connections": dict(mapping) if isinstance(mapping, dict) else {},
    }


def save_orchestrator(store, body: dict, known_ids: set[str]) -> dict:
    prompt = body.get("prompt") if isinstance(body.get("prompt"), str) else ""
    task_prompt = body.get("task_prompt") if isinstance(body.get("task_prompt"), str) else ""
    raw_ids = body.get("connection_ids") if isinstance(body.get("connection_ids"), list) else []
    ids: list[str] = []
    for item in raw_ids:
        text = str(item or "").strip()
        if text and text not in ids:
            ids.append(text)
    unknown = [item for item in ids if item not in known_ids]
    if unknown:
        raise ValueError("Unknown connection.")
    model_connection_id = str(body.get("model_connection_id") or "").strip()
    if model_connection_id and model_connection_id not in ids:
        raise ValueError("Orchestrator model is not in the allowed list.")
    store.set_flag(PROMPT_FLAG, prompt)
    store.set_flag(TASK_FLAG, task_prompt)
    store.set_flag(ALLOWED_FLAG, ids)
    store.set_flag(ORCH_CONN_FLAG, model_connection_id)
    return orchestrator_view(store)


def bind_agent_connection(store, agent_id: str, connection_id: str) -> None:
    """Remember which allowed connection an agent card uses. Empty clears it."""

    mapping = store.get_flag(AGENT_CONN_FLAG)
    current = dict(mapping) if isinstance(mapping, dict) else {}
    connection_id = str(connection_id or "").strip()
    if not connection_id:
        current.pop(agent_id, None)
        store.set_flag(AGENT_CONN_FLAG, current)
        return
    if connection_id not in allowed_connection_ids(store):
        raise ValueError("connection is not allowed")
    current[agent_id] = connection_id
    store.set_flag(AGENT_CONN_FLAG, current)

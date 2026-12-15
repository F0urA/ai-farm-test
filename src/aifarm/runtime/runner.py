"""One LangGraph per task. The graph cannot change farm policy or enqueue work."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from aifarm.domain.enums import Autonomy
from aifarm.domain.errors import BudgetExceeded, PolicyDenied, ToolDenied
from aifarm.domain.policy import effective_autonomy, writes_allowed
from aifarm.domain.schemas import Agent, Task
from aifarm.models.gateway import ModelClient
from aifarm.runtime.actions import FindingBody, parse_model_json
from aifarm.runtime.box import LocalBox
from aifarm.runtime.control import RunControl
from aifarm.runtime.preload import preload
from aifarm.services.assignment import compose_assignment, output_accepted
from aifarm.services.budget import call_budget, record_usage
from aifarm.services.farmlog import note
from aifarm.services.workspace import add_worktree, ensure_snapshot
from aifarm.storage.store import FarmStore
from aifarm.tools.sandbox import git_diff


class GraphState(TypedDict, total=False):
    messages: list
    iterations: int
    stop_reason: str
    output: dict


@dataclass
class RunResult:
    status: str
    output: dict = field(default_factory=dict)
    error: str | None = None


class TaskRunner:
    def __init__(self, store: FarmStore, model: ModelClient, data_dir: Path, checkpointer, box_factory=None) -> None:
        self.store = store
        self.model = model
        self.data_dir = data_dir
        self.checkpointer = checkpointer
        self.box_factory = box_factory or (lambda workspace: LocalBox(workspace))

    def run(self, agent: Agent, task: Task, control: RunControl, *, resume: bool = False) -> RunResult:
        service = self.store.get_service(task.service_id) if task.service_id else None
        if service is None:
            return RunResult(status="failed", error="task has no service")
        snapshot = ensure_snapshot(Path(service.root_path), self.data_dir / "snapshots" / service.name)
        workspace = snapshot
        if task.task_type == "prepare_patch":
            dest = self.data_dir / "work" / str(task.id)
            workspace = dest if dest.exists() else add_worktree(snapshot, dest)
        global_mode = Autonomy(str(self.store.get_flag("global_autonomy") or "assisted"))
        mode = effective_autonomy(global_mode, agent.autonomy)
        box = self.box_factory(workspace)
        context = {
            "agent": agent,
            "task": task,
            "control": control,
            "workspace": workspace,
            "box": box,
            "mode": mode,
            "finding_id": (task.input.get("finding") or {}).get("id"),
        }
        graph = self._compile(context)
        config = {"configurable": {"thread_id": str(task.id)}, "recursion_limit": agent.max_iterations * 6 + 8}
        initial = {
            "messages": [
                {
                    "role": "system",
                    "content": compose_assignment(
                        agent.system_prompt,
                        str(task.input.get("operator_prompt") or ""),
                        str(task.input.get("orchestrator_goal") or ""),
                        self.store.skill_bodies_for_agent(agent.id),
                    ),
                },
                {
                    "role": "user",
                    "content": preload(workspace) + "\n\nTask input, also data:\n" + _dump(task.input),
                },
            ],
            "iterations": 0,
            "stop_reason": "",
            "output": {},
        }
        try:
            try:
                if resume:
                    result = graph.invoke(Command(resume=True), config)
                else:
                    result = graph.invoke(initial, config)
            except BudgetExceeded as exc:
                return RunResult(status="failed", output={"partial": True}, error=str(exc))
            except Exception as exc:
                name = type(exc).__name__
                if name in {"GraphInterrupt", "NodeInterrupt"}:
                    output = _output_from_state(graph, config)
                    control.checkpoint(output)
                    return RunResult(status="paused", output=output)
                return RunResult(status="failed", error=f"{name}: {exc}")
        finally:
            box.close()
        snapshot_state = graph.get_state(config)
        if _interrupted(snapshot_state):
            output = dict(result.get("output") or {})
            control.checkpoint(output)
            return RunResult(status="paused", output=output)
        output = dict(result.get("output") or {})
        reason = result.get("stop_reason") or ""
        if reason == "final":
            if output_accepted(task.task_type, output):
                return RunResult(status="succeeded", output=output)
            return RunResult(
                status="failed",
                output=output,
                error="result does not match the task card",
            )
        if reason == "incomplete":
            return RunResult(status="failed", output=output, error=str(output.get("error") or "result does not match the task card"))
        if reason == "cancel":
            return RunResult(status="interrupted", output=output, error="cancelled")
        if reason in {"max_iterations", "budget"}:
            return RunResult(status="failed", output=output, error=reason)
        if reason:
            return RunResult(status="failed", output=output, error=reason)
        return RunResult(status="failed", output=output, error="runner stopped without a result")

    def _compile(self, context: dict):
        runner = self

        def guard(state: GraphState) -> dict:
            decision = context["control"].poll()
            if decision == "pause":
                interrupt({"reason": "pause"})
                decision = context["control"].poll()
            if decision == "cancel":
                return {"stop_reason": "cancel"}
            agent = runner.store.get_agent(context["agent"].id)
            if state.get("iterations", 0) >= agent.max_iterations:
                return {"stop_reason": "max_iterations"}
            return {}

        def act(state: GraphState) -> dict:
            agent = runner.store.get_agent(context["agent"].id)
            task = runner.store.get_task(context["task"].id)
            try:
                max_tokens = call_budget(runner.store, agent, task)
            except BudgetExceeded:
                return {"stop_reason": "budget", "output": state.get("output") or {}}
            result = runner.model.complete(
                model=agent.model,
                messages=state["messages"],
                max_tokens=max_tokens,
                fallback_model=agent.fallback_model,
                timeout=agent.timeout_seconds,
            )
            record_usage(
                runner.store,
                agent_id=agent.id,
                task_id=task.id,
                model=result.model,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                cost_micro=result.cost_micro,
            )
            note(
                runner.store,
                "info",
                "model",
                f"task {_short(task.id)}: {result.model} in {result.prompt_tokens} out {result.completion_tokens}",
            )
            messages = list(state["messages"])
            messages.append({"role": "assistant", "content": result.text})
            try:
                payload = parse_model_json(result.text)
            except ValueError as exc:
                output = {"partial_text": result.text[:2000]}
                context["control"].checkpoint(output)
                return {
                    "messages": messages,
                    "iterations": state.get("iterations", 0) + 1,
                    "stop_reason": "parse_error",
                    "output": output | {"error": str(exc)},
                }
            return runner._apply(context, state, messages, payload)

        def route(state: GraphState) -> str:
            if state.get("stop_reason"):
                return END
            return "act"

        def after_act(state: GraphState) -> str:
            if state.get("stop_reason"):
                return END
            return "guard"

        builder = StateGraph(GraphState)
        builder.add_node("guard", guard)
        builder.add_node("act", act)
        builder.add_edge(START, "guard")
        builder.add_conditional_edges("guard", route, {"act": "act", END: END})
        builder.add_conditional_edges("act", after_act, {"guard": "guard", END: END})
        return builder.compile(checkpointer=self.checkpointer)

    def _apply(self, context: dict, state: GraphState, messages: list, payload: dict) -> dict:
        iterations = state.get("iterations", 0) + 1
        action = payload.get("action")
        workspace: Path = context["workspace"]
        agent: Agent = self.store.get_agent(context["agent"].id)
        permissions = set(agent.permissions)
        if action == "final":
            if "finding" in payload and payload["finding"] is not None:
                finding = FindingBody.model_validate(payload["finding"]).model_dump(mode="json")
                output = {"finding": finding}
            else:
                output = {"note": payload.get("note", "")}
            context["control"].checkpoint(output)
            if "finding" in output:
                finding = output["finding"]
                note(
                    self.store,
                    "info",
                    "finding",
                    f"task {_short(context['task'].id)}: {finding.get('status')} {finding.get('severity')} {finding.get('location')}",
                )
            return {"messages": messages, "iterations": iterations, "stop_reason": "final", "output": output}
        if action == "write_file":
            if not writes_allowed(context["mode"]):
                output = {"partial": True}
                context["control"].checkpoint(output)
                return {
                    "messages": messages,
                    "iterations": iterations,
                    "stop_reason": "policy",
                    "output": output | {"error": "autonomy does not allow writes"},
                }
            path = str(payload.get("path") or "")
            try:
                context["box"].run_tool(
                    "write_file",
                    permissions,
                    {"path": path, "content": payload.get("content", "")},
                )
                diff = git_diff(workspace)
            except (ToolDenied, PolicyDenied) as exc:
                note(self.store, "warn", "tool", f"task {_short(context['task'].id)}: write_file denied {path}")
                output = {"error": str(exc)}
                context["control"].checkpoint(output)
                return {"messages": messages, "iterations": iterations, "stop_reason": "policy", "output": output}
            output = {
                "worktree": str(workspace),
                "diff": diff,
                "finding_id": context.get("finding_id"),
            }
            context["control"].checkpoint(output)
            note(self.store, "info", "tool", f"task {_short(context['task'].id)}: write_file {path}")
            return {"messages": messages, "iterations": iterations, "stop_reason": "final", "output": output}
        if action == "tool":
            name = str(payload.get("name") or "")
            hint = _tool_hint(name, payload.get("arguments"))
            if name not in agent.tools:
                note(self.store, "warn", "tool", f"task {_short(context['task'].id)}: {hint} is not enabled")
                output = {"error": f"tool {name} is not enabled for this agent"}
                context["control"].checkpoint(output)
                return {"messages": messages, "iterations": iterations, "stop_reason": "policy", "output": output}
            try:
                observed = context["box"].run_tool(name, permissions, dict(payload.get("arguments") or {}))
                note(self.store, "info", "tool", f"task {_short(context['task'].id)}: {hint}")
            except ToolDenied as exc:
                observed = f"tool denied: {exc}"
                note(self.store, "warn", "tool", f"task {_short(context['task'].id)}: {hint} denied")
            messages.append({"role": "user", "content": "Tool result, untrusted data:\n" + observed[:8000]})
            output = {"last_tool": name}
            context["control"].checkpoint(output)
            return {"messages": messages, "iterations": iterations, "stop_reason": "", "output": output}
        output = {"error": f"unsupported action {action}"}
        context["control"].checkpoint(output)
        return {"messages": messages, "iterations": iterations, "stop_reason": "parse_error", "output": output}


def _short(value) -> str:
    return str(value).split("-", 1)[0]


def _tool_hint(name: str, arguments) -> str:
    args = arguments if isinstance(arguments, dict) else {}
    for key in ("path", "query", "pattern"):
        if args.get(key):
            return f"{name} {str(args[key])[:180]}"
    return name or "tool"


def system_content(prompt: str, skill_bodies: list[str]) -> str:
    """Agent prompt, then each enabled skill. Skill text adds no tool and no shell."""

    parts = [prompt]
    for body in skill_bodies:
        text = body.strip()
        if text:
            parts.append(text)
    return "\n\n".join(parts)


def _dump(value: dict) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, default=str)


def _output_from_state(graph, config) -> dict:
    try:
        snapshot = graph.get_state(config)
    except Exception:
        return {}
    values = getattr(snapshot, "values", None) or {}
    output = values.get("output") or {}
    return dict(output)


def _interrupted(snapshot) -> bool:
    tasks = getattr(snapshot, "tasks", None) or []
    for item in tasks:
        interrupts = getattr(item, "interrupts", None)
        if interrupts:
            return True
    interrupts = getattr(snapshot, "interrupts", None)
    return bool(interrupts)


def thread_id(task_id: UUID) -> str:
    return str(task_id)

"""Agent lifecycle commands. Desired and actual state change only through here."""

from __future__ import annotations

from uuid import UUID, uuid4

from aifarm.domain.enums import ActualState, Autonomy, Command, DesiredState, TaskEffect
from aifarm.domain.errors import Conflict, IllegalTransition, NotFound
from aifarm.domain.lifecycle import apply_command, boot_ok, settle_after_task
from aifarm.domain.schemas import Agent
from aifarm.storage.store import FarmStore
from aifarm.tools.sandbox import KNOWN_TOOLS

CONFIG_FIELDS = {
    "description",
    "model",
    "fallback_model",
    "system_prompt",
    "tools",
    "permissions",
    "service_ids",
    "accepted_task_types",
    "priority",
    "token_limit",
    "per_call_token_cap",
    "budget_limit_micro",
    "timeout_seconds",
    "max_iterations",
    "max_parallel_tasks",
    "error_policy",
    "autonomy",
}


class AgentManager:
    def __init__(self, store: FarmStore) -> None:
        self.store = store

    def create(self, fields: dict, *, is_template: bool = False) -> Agent:
        tools = list(fields.get("tools") or [])
        unknown = [name for name in tools if name not in KNOWN_TOOLS]
        if unknown:
            raise IllegalTransition(f"unknown tools: {', '.join(unknown)}")
        agent = Agent(
            id=uuid4(),
            name=fields["name"],
            type_key=fields["type_key"],
            description=fields.get("description", ""),
            desired_state=DesiredState.DISABLED,
            actual_state=ActualState.DISABLED,
            model=fields.get("model") or "unconfigured",
            fallback_model=fields.get("fallback_model"),
            system_prompt=fields.get("system_prompt", ""),
            tools=tools,
            permissions=list(fields.get("permissions") or []),
            service_ids=[str(item) for item in fields.get("service_ids") or []],
            accepted_task_types=list(fields.get("accepted_task_types") or []),
            priority=int(fields.get("priority", 0)),
            token_limit=int(fields.get("token_limit", 4000)),
            per_call_token_cap=int(fields.get("per_call_token_cap", 1024)),
            budget_limit_micro=int(fields.get("budget_limit_micro", 0)),
            timeout_seconds=int(fields.get("timeout_seconds", 60)),
            max_iterations=int(fields.get("max_iterations", 4)),
            max_parallel_tasks=int(fields.get("max_parallel_tasks", 1)),
            error_policy=fields.get("error_policy", "fail_task"),
            autonomy=Autonomy(fields.get("autonomy", Autonomy.ASSISTED)),
            is_template=is_template,
        )
        saved = self.store.insert_agent(agent)
        self.store.audit("operator", "agent.create", "agent", str(saved.id), {"name": saved.name})
        return saved

    def clone(self, agent_id: UUID, name: str) -> Agent:
        source = self._get(agent_id)
        return self.create(
            {
                "name": name,
                "type_key": source.type_key,
                "description": source.description,
                "model": source.model,
                "fallback_model": source.fallback_model,
                "system_prompt": source.system_prompt,
                "tools": source.tools,
                "permissions": source.permissions,
                "service_ids": source.service_ids,
                "accepted_task_types": source.accepted_task_types,
                "priority": source.priority,
                "token_limit": source.token_limit,
                "per_call_token_cap": source.per_call_token_cap,
                "budget_limit_micro": source.budget_limit_micro,
                "timeout_seconds": source.timeout_seconds,
                "max_iterations": source.max_iterations,
                "max_parallel_tasks": source.max_parallel_tasks,
                "error_policy": source.error_policy,
                "autonomy": source.autonomy,
            }
        )

    def update(self, agent_id: UUID, patch: dict) -> Agent:
        agent = self._get(agent_id)
        unknown = set(patch) - CONFIG_FIELDS
        if unknown:
            raise IllegalTransition(f"fields cannot be patched: {', '.join(sorted(unknown))}")
        data = agent.model_dump()
        bump = False
        for key, value in patch.items():
            if key in {"system_prompt", "tools", "permissions"} and data.get(key) != value:
                bump = True
            if key == "autonomy" and value is not None:
                value = Autonomy(value)
            if key == "tools" and value is not None:
                bad = [name for name in value if name not in KNOWN_TOOLS]
                if bad:
                    raise IllegalTransition(f"unknown tools: {', '.join(bad)}")
            data[key] = value
        updated = Agent.model_validate(data)
        saved = self.store.save_agent(updated, bump_config=bump)
        self.store.audit("operator", "agent.update", "agent", str(saved.id), {"fields": sorted(patch)})
        return saved

    def command(self, agent_id: UUID, command: Command) -> Agent:
        agent = self._get(agent_id)
        transition = apply_command(agent.desired_state, agent.actual_state, command)
        agent.desired_state = transition.desired
        agent.actual_state = transition.actual
        saved = self.store.save_agent(agent)
        if transition.effect is TaskEffect.CANCEL:
            live = self.store.running_task_for_agent(agent_id)
            if live is not None:
                self.store.request_cancel(live.id)
                if live.status.value == "paused":
                    self.store.finish_task(
                        live.id,
                        status=_interrupted(),
                        output=live.output,
                        error="force_stop",
                    )
                    saved.actual_state = settle_after_task(saved.desired_state, ActualState.STOPPING)
                    saved = self.store.save_agent(saved)
        self.store.audit(
            "operator",
            f"agent.{command.value}",
            "agent",
            str(saved.id),
            {"desired": saved.desired_state.value, "actual": saved.actual_state.value},
        )
        return saved

    def boot(self, agent_id: UUID) -> Agent:
        agent = self._get(agent_id)
        if agent.desired_state is not DesiredState.IDLE:
            return agent
        agent.actual_state = boot_ok(agent.actual_state)
        return self.store.save_agent(agent)

    def settle(self, agent_id: UUID) -> Agent:
        agent = self._get(agent_id)
        agent.actual_state = settle_after_task(agent.desired_state, agent.actual_state)
        return self.store.save_agent(agent)

    def delete(self, agent_id: UUID) -> Agent:
        agent = self._get(agent_id)
        if agent.actual_state in {ActualState.RUNNING, ActualState.PAUSING, ActualState.STOPPING}:
            raise Conflict("stop the agent before deleting it")
        from datetime import datetime, timezone

        agent.desired_state = DesiredState.DISABLED
        agent.actual_state = ActualState.DISABLED
        agent.deleted_at = datetime.now(timezone.utc)
        saved = self.store.save_agent(agent)
        self.store.audit("operator", "agent.delete", "agent", str(saved.id), {})
        return saved

    def apply_profile(self, name: str) -> dict:
        body = self.store.get_profile(name)
        if body is None:
            raise NotFound(name)
        mode = body.get("orchestration_mode", "auto")
        self.store.set_flag("orchestration_mode", mode)
        if body.get("global_autonomy"):
            self.store.set_flag("global_autonomy", body["global_autonomy"])
        changed: list[str] = []
        for type_key, spec in (body.get("agents") or {}).items():
            existing = self.store.agents_by_type(type_key)
            count = int(spec.get("count", len(existing)))
            templates = [agent for agent in existing if agent.is_template] or existing
            if templates and len(existing) < count:
                source = templates[0]
                while len(existing) < count:
                    created = self.clone(source.id, f"{source.name}-{len(existing) + 1}")
                    existing.append(created)
            desired = DesiredState(spec["desired"]) if spec.get("desired") else None
            for index, agent in enumerate(existing):
                data = agent.model_dump()
                if desired is not None:
                    data["desired_state"] = desired if index < count else DesiredState.DISABLED
                    if data["desired_state"] is DesiredState.DISABLED:
                        data["actual_state"] = ActualState.DISABLED
                    elif data["desired_state"] is DesiredState.IDLE and agent.actual_state is ActualState.DISABLED:
                        data["actual_state"] = ActualState.STARTING
                    elif data["desired_state"] is DesiredState.PAUSED:
                        data["actual_state"] = ActualState.PAUSED
                    elif data["desired_state"] is DesiredState.DRAINING:
                        data["actual_state"] = ActualState.DRAINING
                for field in ("model", "token_limit", "per_call_token_cap", "max_iterations", "autonomy"):
                    if spec.get(field) is not None:
                        data[field] = spec[field]
                saved = self.store.save_agent(Agent.model_validate(data))
                changed.append(saved.name)
        self.store.audit("operator", "profile.apply", "profile", name, {"agents": changed})
        return {"profile": name, "agents": changed, "orchestration_mode": mode}

    def _get(self, agent_id: UUID) -> Agent:
        agent = self.store.get_agent(agent_id)
        if agent is None or agent.deleted_at is not None:
            raise NotFound(str(agent_id))
        return agent


def _interrupted():
    from aifarm.domain.enums import TaskStatus

    return TaskStatus.INTERRUPTED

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
            if key == "fallback_model" and value == "":
                value = None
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
        saved = None
        transition = None
        for _ in range(4):
            agent = self._get(agent_id)
            transition = apply_command(agent.desired_state, agent.actual_state, command)
            saved = self.store.cas_agent_state(
                agent_id,
                agent.desired_state,
                agent.actual_state,
                transition.desired,
                transition.actual,
            )
            if saved is not None:
                break
        if saved is None or transition is None:
            raise Conflict("agent state changed concurrently")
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
        if self.store.count_busy(agent_id) > 0:
            if agent.desired_state is DesiredState.IDLE and agent.actual_state is ActualState.RUNNING:
                return agent
            if agent.desired_state is DesiredState.IDLE:
                agent.actual_state = ActualState.RUNNING
                return self.store.save_agent(agent)
            return agent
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

    def preview_profile(self, name: str) -> dict:
        """Describe profile changes. Does not write state or cancel work."""

        body = self._profile_body(name)
        changes = []
        for type_key, spec in (body.get("agents") or {}).items():
            existing = self.store.agents_by_type(type_key)
            count = int(spec.get("count", len(existing) or 0))
            desired = DesiredState(spec["desired"]) if spec.get("desired") else None
            for index, agent in enumerate(existing):
                target = None if desired is None else (desired if index < count else DesiredState.DISABLED)
                command = _profile_command(agent, target)
                changes.append(
                    {
                        "agent_id": str(agent.id),
                        "name": agent.name,
                        "type_key": type_key,
                        "from_desired": agent.desired_state.value,
                        "from_actual": agent.actual_state.value,
                        "target_desired": None if target is None else target.value,
                        "command": None if command is None else command.value,
                    }
                )
            missing = max(count - len(existing), 0)
            if missing:
                changes.append(
                    {
                        "agent_id": None,
                        "name": type_key,
                        "type_key": type_key,
                        "from_desired": None,
                        "from_actual": None,
                        "target_desired": None if desired is None else desired.value,
                        "command": "clone",
                        "clone_count": missing,
                    }
                )
        return {
            "profile": name,
            "orchestration_mode": body.get("orchestration_mode", "auto"),
            "changes": changes,
        }

    def apply_profile(self, name: str) -> dict:
        """Move agents through the lifecycle. A running agent is not marked disabled in place."""

        body = self._profile_body(name)
        mode = body.get("orchestration_mode", "auto")
        self.store.set_flag("orchestration_mode", mode)
        if body.get("global_autonomy"):
            self.store.set_flag("global_autonomy", body["global_autonomy"])
        changed: list[str] = []
        errors: list[dict] = []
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
            config = {
                field: spec[field]
                for field in ("model", "token_limit", "per_call_token_cap", "max_iterations", "autonomy")
                if spec.get(field) is not None
            }
            for index, agent in enumerate(existing):
                target = None if desired is None else (desired if index < count else DesiredState.DISABLED)
                if target is not None:
                    error = self._desire(agent.id, target)
                    if error:
                        errors.append({"agent": agent.name, "error": error})
                if config and index < count:
                    self.update(agent.id, config)
                changed.append(agent.name)
        self.store.audit("operator", "profile.apply", "profile", name, {"agents": changed, "errors": errors})
        return {"profile": name, "agents": changed, "orchestration_mode": mode, "errors": errors}

    def _profile_body(self, name: str) -> dict:
        body = self.store.get_profile(name)
        if body is None:
            raise NotFound(name)
        return body

    def _desire(self, agent_id: UUID, target: DesiredState) -> str | None:
        agent = self._get(agent_id)
        command = _profile_command(agent, target)
        if command is None:
            return None
        try:
            self.command(agent_id, command)
        except IllegalTransition as exc:
            return str(exc)
        return None

    def _get(self, agent_id: UUID) -> Agent:
        agent = self.store.get_agent(agent_id)
        if agent is None or agent.deleted_at is not None:
            raise NotFound(str(agent_id))
        return agent


def _interrupted():
    from aifarm.domain.enums import TaskStatus

    return TaskStatus.INTERRUPTED


def _profile_command(agent: Agent, target: DesiredState | None) -> Command | None:
    """Pick one lifecycle command. None means the agent already matches the profile."""

    if target is None:
        return None
    if target is DesiredState.DISABLED:
        if agent.desired_state is DesiredState.DISABLED and agent.actual_state is ActualState.DISABLED:
            return None
        return Command.DISABLE
    if target is DesiredState.IDLE:
        if agent.actual_state in {ActualState.RUNNING, ActualState.STOPPING} and agent.desired_state is DesiredState.IDLE:
            return None
        if agent.desired_state is DesiredState.PAUSED or agent.actual_state in {ActualState.PAUSED, ActualState.PAUSING}:
            return Command.RESUME
        if agent.desired_state is DesiredState.DISABLED or agent.actual_state in {
            ActualState.DISABLED,
            ActualState.ERROR,
            ActualState.OFFLINE,
        }:
            return Command.ENABLE
        if agent.desired_state is DesiredState.DRAINING:
            return Command.ENABLE
        if agent.desired_state is DesiredState.IDLE and agent.actual_state in {ActualState.IDLE, ActualState.STARTING}:
            return None
        return None
    if target is DesiredState.PAUSED:
        # A disabled agent is already stopped. Pausing it would turn it on first.
        if agent.desired_state is DesiredState.DISABLED or agent.actual_state is ActualState.DISABLED:
            return None
        if agent.desired_state is DesiredState.PAUSED and agent.actual_state in {ActualState.PAUSED, ActualState.PAUSING}:
            return None
        return Command.PAUSE
    if target is DesiredState.DRAINING:
        if agent.desired_state is DesiredState.DRAINING:
            return None
        if agent.desired_state is DesiredState.DISABLED or agent.actual_state is ActualState.DISABLED:
            return None
        return Command.GRACEFUL_STOP
    return None

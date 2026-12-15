"""Task intake and follow-ups.

A model may propose how to split one operator request. This module decides
whether each proposed task is created and which agent receives it. It does not
ask a model whether a task is allowed to run.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from aifarm.domain.enums import Autonomy, FindingStatus, PatchStatus, TaskStatus
from aifarm.domain.errors import Conflict, NotFound, PolicyDenied
from aifarm.domain.schemas import Approval, Finding, Patch, Task
from aifarm.services.assignment import TASK_FLAG, allowed_connection_ids, pick_connection
from aifarm.services.farmlog import note
from aifarm.services.followups import research_followup, validation_followup
from aifarm.storage.store import FarmStore


class Orchestrator:
    def __init__(self, store: FarmStore) -> None:
        self.store = store

    def submit(self, fields: dict, *, actor: str = "operator") -> Task:
        if self.store.kill_switch():
            raise PolicyDenied("kill switch is on")
        service_id = fields.get("service_id")
        if service_id is not None:
            service = self.store.get_service(UUID(str(service_id)))
            if service is None:
                raise NotFound("service")
            if not service.analysis_enabled:
                raise PolicyDenied("analysis is disabled for this service")
        task = Task(
            id=uuid4(),
            parent_id=_uuid(fields.get("parent_id")),
            service_id=_uuid(service_id),
            task_type=fields["task_type"],
            priority=int(fields.get("priority", 0)),
            status=TaskStatus.PENDING,
            required_capabilities=list(fields.get("required_capabilities") or [fields["task_type"]]),
            input=dict(fields.get("input") or {}),
            idempotency_key=fields.get("idempotency_key"),
        )
        if "token_limit" not in task.input and fields.get("token_limit"):
            task.input["token_limit"] = int(fields["token_limit"])
        saved = self.store.create_task(task, depends_on=_uuid_list(fields.get("depends_on")))
        self.store.audit(actor, "task.create", "task", str(saved.id), {"type": saved.task_type})
        return saved

    def receive(
        self,
        call: dict,
        messages: list[dict],
        profiles=None,
        *,
        operator_card: str | None = None,
        service_name: str | None = None,
        service_id: UUID | None = None,
    ) -> dict:
        """Take one operator request, split it, and assign the pieces to agents.

        operator_card, when set, is stored in full on each child. The model still
        sees only the first 2000 characters of the operator message. A pinned
        service_name rejects an assignment that names a different service.
        """

        from aifarm.services.lead import propose

        model_messages = _model_messages(messages, operator_card)
        proposal = propose(self.store, call, model_messages, profiles)
        base = {
            "say": proposal["say"],
            "model": proposal["model"],
            "prompt_tokens": proposal["prompt_tokens"],
            "completion_tokens": proposal["completion_tokens"],
            "cost_micro": proposal["cost_micro"],
            "streamed": False,
        }
        items = proposal["items"]
        if not items:
            note(self.store, "info", "orchestrator", "lead returned no assignments")
            return {**base, "assignments": [], "task_id": None}

        brief = _operator_brief(model_messages)
        parent_input = {"brief": brief}
        if operator_card is not None:
            parent_input["operator_prompt"] = operator_card
            if service_name:
                parent_input["service"] = service_name
        parent_fields: dict = {"task_type": "orchestrate", "input": parent_input}
        if service_id is not None:
            parent_fields["service_id"] = str(service_id)
        try:
            parent = self.submit(parent_fields, actor="orchestrator")
        except (PolicyDenied, Conflict, NotFound) as exc:
            note(self.store, "warn", "orchestrator", f"task was not opened: {exc}")
            return {
                **base,
                "assignments": [{"ok": False, "error": str(exc)} for _ in items],
                "task_id": None,
            }

        outcomes = []
        child_ids = []
        for item in items:
            outcome = self._dispatch(
                item,
                parent_id=parent.id,
                operator_card=operator_card,
                service_name=service_name,
            )
            outcomes.append(outcome)
            if outcome.get("ok"):
                child_ids.append(outcome["task_id"])
        output = {"brief": brief, "say": proposal["say"], "children": child_ids, "assignments": outcomes}
        if child_ids:
            self.store.finish_task(parent.id, status=TaskStatus.SUCCEEDED, output=output)
        else:
            self.store.finish_task(
                parent.id,
                status=TaskStatus.FAILED,
                output=output,
                error="no assignment accepted",
            )
        return {**base, "assignments": outcomes, "task_id": str(parent.id)}

    def cancel(self, task_id: UUID) -> Task:
        task = self._task(task_id)
        if task.status in {TaskStatus.SUCCEEDED, TaskStatus.CANCELLED}:
            raise Conflict(f"task is {task.status.value}")
        self.store.request_cancel(task_id)
        if task.status in {TaskStatus.PENDING, TaskStatus.AWAITING_APPROVAL, TaskStatus.PAUSED}:
            self.store.finish_task(task_id, status=TaskStatus.CANCELLED, output=task.output, error="cancelled")
        self.store.audit("operator", "task.cancel", "task", str(task_id), {})
        return self._task(task_id)

    def reassign(self, task_id: UUID, agent_id: UUID, *, actor: str = "operator") -> Task:
        task = self._task(task_id)
        if task.status not in {TaskStatus.PENDING, TaskStatus.PAUSED, TaskStatus.INTERRUPTED, TaskStatus.FAILED}:
            raise Conflict("stop the task before reassigning it")
        agent = self.store.get_agent(agent_id)
        if agent is None or agent.deleted_at is not None:
            raise NotFound("agent")
        if task.task_type not in agent.accepted_task_types:
            raise Conflict("agent does not accept this task type")
        if agent.desired_state.value == "DISABLED":
            raise Conflict("agent is disabled")
        saved = self.store.set_task_status(task_id, TaskStatus.PENDING, assigned_agent_id=agent_id)
        self.store.audit(actor, "task.reassign", "task", str(task_id), {"agent_id": str(agent_id)})
        return saved

    def on_success(self, task: Task, output: dict) -> Task | None:
        mode = str(self.store.get_flag("orchestration_mode") or "auto")
        global_mode = Autonomy(str(self.store.get_flag("global_autonomy") or "assisted"))
        if task.task_type == "research_service":
            finding_body = output.get("finding")
            if not isinstance(finding_body, dict):
                return None
            finding = self._store_finding(task, finding_body)
            agent = self.store.get_agent(task.assigned_agent_id) if task.assigned_agent_id else None
            agent_mode = agent.autonomy if agent else Autonomy.ADVISORY
            spec = research_followup(
                parent_id=task.id,
                service_id=task.service_id,
                finding={**finding_body, "id": str(finding.id), "token_limit": task.input.get("token_limit", 4000)},
                global_mode=global_mode,
                agent_mode=agent_mode,
                orchestration_mode=mode,
            )
            if spec is None:
                return None
            return self._insert_followup(spec, task)
        if task.task_type == "prepare_patch" and output.get("worktree"):
            patch = record_patch(
                self.store,
                task=task,
                finding_id=_uuid(output.get("finding_id")),
                worktree=str(output["worktree"]),
                diff=str(output.get("diff") or ""),
            )
            spec = validation_followup(
                parent_id=task.id,
                service_id=task.service_id,
                patch_id=patch.id,
                worktree=str(output["worktree"]),
            )
            return self._insert_followup(spec, task)
        return None

    def decide(self, approval_id: UUID, decision: str) -> Task:
        approval = self.store.get_approval(approval_id)
        if approval is None:
            raise NotFound("approval")
        if approval.status != "pending":
            raise Conflict("approval is already decided")
        if decision not in {"approve", "reject"}:
            raise Conflict("decision must be approve or reject")
        approval.status = "approved" if decision == "approve" else "rejected"
        self.store.save_approval(approval)
        if decision == "approve":
            saved = self.store.set_task_status(approval.task_id, TaskStatus.PENDING)
        else:
            task = self._task(approval.task_id)
            self.store.finish_task(task.id, status=TaskStatus.CANCELLED, output=task.output, error="approval_rejected")
            saved = self._task(approval.task_id)
        self.store.audit("operator", f"approval.{decision}", "approval", str(approval_id), {})
        return saved

    def _dispatch(
        self,
        item: dict,
        *,
        parent_id: UUID,
        operator_card: str | None = None,
        service_name: str | None = None,
    ) -> dict:
        from aifarm.services.lead import ALLOWED_TASK_TYPES

        def reject(error: str) -> dict:
            note(self.store, "warn", "orchestrator", error)
            return {"ok": False, "error": error}

        task_type = str(item.get("task_type") or "")
        if task_type not in ALLOWED_TASK_TYPES:
            return reject(f"task type {task_type or '(empty)'} is not allowed")
        asked = str(item.get("service") or "")
        service = self.store.get_service_by_name(asked)
        if service is None:
            return reject(f"unknown service {asked or '(empty)'}")
        if service_name is not None and service.name != service_name:
            return reject(f"service must be {service_name}")
        agent = None
        agent_name = str(item.get("agent") or "")
        if agent_name:
            agent = next(
                (row for row in self.store.list_agents() if row.name == agent_name and row.deleted_at is None),
                None,
            )
            if agent is None:
                return reject(f"unknown agent {agent_name}")
            if agent.desired_state.value == "DISABLED":
                return reject(f"{agent_name} is disabled")
            if task_type not in agent.accepted_task_types:
                return reject(f"{agent_name} does not accept {task_type}")
        instruction = str(item.get("instruction") or "")
        connection_id, connection_error = pick_connection(
            allowed_connection_ids(self.store),
            str(item.get("connection_id") or ""),
        )
        if connection_error:
            return reject(connection_error)
        if operator_card is not None:
            operator_prompt = operator_card
        else:
            card = self.store.get_flag(TASK_FLAG)
            operator_prompt = card if isinstance(card, str) else ""
        task = None
        try:
            task = self.submit(
                {
                    "task_type": task_type,
                    "service_id": service.id,
                    "parent_id": parent_id,
                    "input": {
                        "brief": instruction[:2000],
                        "operator_prompt": operator_prompt,
                        "orchestrator_goal": instruction,
                        "connection_id": connection_id,
                    },
                },
                actor="orchestrator",
            )
            if agent is not None:
                task = self.reassign(task.id, agent.id, actor="orchestrator")
        except (PolicyDenied, Conflict, NotFound) as exc:
            if task is not None:
                try:
                    self.cancel(task.id)
                except (PolicyDenied, Conflict, NotFound):
                    pass
            return reject(str(exc))
        who = agent.name if agent else ""
        note(
            self.store,
            "info",
            "orchestrator",
            f"task {_short(task.id)}: assigned {task_type} on {service.name}" + (f" to {who}" if who else ""),
        )
        return {
            "ok": True,
            "task_id": str(task.id),
            "task_type": task_type,
            "service": service.name,
            "agent": who,
        }

    def _task(self, task_id: UUID) -> Task:
        task = self.store.get_task(task_id)
        if task is None:
            raise NotFound(str(task_id))
        return task

    def _store_finding(self, task: Task, body: dict) -> Finding:
        finding = Finding(
            id=uuid4(),
            task_id=task.id,
            service_id=task.service_id,
            status=FindingStatus(body["status"]),
            location=str(body["location"]),
            root_cause=str(body["root_cause"]),
            evidence=str(body["evidence"]),
            severity=str(body["severity"]),
            confidence=float(body["confidence"]),
            recommendation=str(body["recommendation"]),
        )
        return self.store.insert_finding(finding)

    def _insert_followup(self, spec: dict, parent: Task | None = None) -> Task:
        payload = dict(spec["input"])
        if parent is not None:
            for key in ("operator_prompt", "orchestrator_goal", "connection_id"):
                if key in parent.input and key not in payload:
                    payload[key] = parent.input[key]
        task = Task(
            id=uuid4(),
            parent_id=spec["parent_id"],
            service_id=spec["service_id"],
            task_type=spec["task_type"],
            status=spec["status"],
            required_capabilities=spec["required_capabilities"],
            input=payload,
            idempotency_key=spec["idempotency_key"],
        )
        saved = self.store.create_task(task, depends_on=spec["depends_on"])
        if spec["needs_approval"] and saved.status is TaskStatus.AWAITING_APPROVAL:
            self.store.insert_approval(
                Approval(id=uuid4(), task_id=saved.id, status="pending", reason="supervised mode")
            )
        return saved


def record_patch(store: FarmStore, *, task: Task, finding_id: UUID | None, worktree: str, diff: str) -> Patch:
    patch = Patch(
        id=uuid4(),
        finding_id=finding_id,
        task_id=task.id,
        service_id=task.service_id,
        worktree_path=worktree,
        diff=diff,
        status=PatchStatus.DRAFT,
    )
    return store.insert_patch(patch)


def _model_messages(messages: list[dict], operator_card: str | None) -> list[dict]:
    """The lead still receives a short operator message. The stored card stays whole."""

    if operator_card is None:
        return messages
    short = []
    for item in messages:
        if str(item.get("role") or "") == "user":
            short.append({"role": "user", "content": str(item.get("content") or "")[:2000]})
        else:
            short.append(dict(item))
    return short


def _operator_brief(messages: list[dict]) -> str:
    for item in reversed(messages):
        if item.get("role") == "user":
            return str(item.get("content") or "")[:2000]
    return ""


def _short(value) -> str:
    return str(value).split("-", 1)[0]


def _uuid(value) -> UUID | None:
    if value in (None, ""):
        return None
    return value if isinstance(value, UUID) else UUID(str(value))


def _uuid_list(value) -> list[UUID]:
    if not value:
        return []
    return [_uuid(item) for item in value]

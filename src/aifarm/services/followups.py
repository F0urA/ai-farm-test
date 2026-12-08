"""Decide the next task in code. Agents cannot insert tasks themselves."""

from uuid import UUID

from aifarm.domain.enums import Autonomy, TaskStatus
from aifarm.domain.policy import effective_autonomy, writes_allowed


def research_followup(
    *,
    parent_id: UUID,
    service_id: UUID | None,
    finding: dict,
    global_mode: Autonomy,
    agent_mode: Autonomy,
    orchestration_mode: str,
) -> dict | None:
    if orchestration_mode != "auto":
        return None
    if finding.get("status") != "confirmed":
        return None
    if not writes_allowed(effective_autonomy(global_mode, agent_mode)):
        return None
    status = TaskStatus.AWAITING_APPROVAL if effective_autonomy(global_mode, agent_mode) is Autonomy.SUPERVISED else TaskStatus.PENDING
    return {
        "task_type": "prepare_patch",
        "parent_id": parent_id,
        "service_id": service_id,
        "status": status,
        "required_capabilities": ["prepare_patch"],
        "input": {"finding": finding, "token_limit": finding.get("token_limit", 4000)},
        "idempotency_key": f"followup:{parent_id}:prepare_patch",
        "depends_on": [parent_id],
        "needs_approval": status is TaskStatus.AWAITING_APPROVAL,
    }


def validation_followup(*, parent_id: UUID, service_id: UUID | None, patch_id: UUID, worktree: str) -> dict:
    return {
        "task_type": "validate_patch",
        "parent_id": parent_id,
        "service_id": service_id,
        "status": TaskStatus.PENDING,
        "required_capabilities": ["validate_patch"],
        "input": {"patch_id": str(patch_id), "worktree": worktree},
        "idempotency_key": f"followup:{parent_id}:validate_patch",
        "depends_on": [parent_id],
        "needs_approval": False,
    }

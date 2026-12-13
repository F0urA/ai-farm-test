"""Row shapes shared by the store, the worker, and the API."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from aifarm.domain.enums import (
    ActualState,
    Autonomy,
    DesiredState,
    FindingStatus,
    PatchStatus,
    TaskStatus,
)


class Agent(BaseModel):
    id: UUID
    name: str
    type_key: str
    description: str = ""
    desired_state: DesiredState
    actual_state: ActualState
    model: str
    fallback_model: str | None = None
    system_prompt: str
    tools: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    service_ids: list[str] = Field(default_factory=list)
    accepted_task_types: list[str] = Field(default_factory=list)
    priority: int = 0
    token_limit: int
    per_call_token_cap: int = 2048
    budget_limit_micro: int = 0
    timeout_seconds: int
    max_iterations: int
    max_parallel_tasks: int = 1
    error_policy: str = "fail_task"
    autonomy: Autonomy = Autonomy.ASSISTED
    config_version: int = 1
    is_template: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None


class Service(BaseModel):
    id: UUID
    name: str
    description: str = ""
    stack: str = ""
    root_path: str
    test_command: list[str] = Field(default_factory=list)
    analysis_enabled: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


class Task(BaseModel):
    id: UUID
    parent_id: UUID | None = None
    service_id: UUID | None = None
    task_type: str
    priority: int = 0
    status: TaskStatus
    assigned_agent_id: UUID | None = None
    required_capabilities: list[str] = Field(default_factory=list)
    input: dict = Field(default_factory=dict)
    output: dict = Field(default_factory=dict)
    evidence: list = Field(default_factory=list)
    confidence: float | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_micro: int = 0
    cancel_requested: bool = False
    idempotency_key: str | None = None
    lease_expires_at: datetime | None = None
    error: str | None = None
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    updated_at: datetime | None = None


class Finding(BaseModel):
    id: UUID
    task_id: UUID
    service_id: UUID
    status: FindingStatus
    location: str
    root_cause: str
    evidence: str
    severity: str
    confidence: float
    recommendation: str
    created_at: datetime | None = None


class Patch(BaseModel):
    id: UUID
    finding_id: UUID | None = None
    task_id: UUID
    service_id: UUID
    worktree_path: str
    diff: str = ""
    status: PatchStatus
    validation_report: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class Skill(BaseModel):
    id: UUID
    name: str
    description: str = ""
    body: str = ""
    agent_ids: list[UUID] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class Approval(BaseModel):
    id: UUID
    task_id: UUID
    status: str
    reason: str = ""
    created_at: datetime | None = None
    decided_at: datetime | None = None


class Usage(BaseModel):
    """cost_micro is null when any call did not return a price. That is not zero."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_micro: int | None = None
    cost_known_micro: int = 0
    unknown_cost_calls: int = 0

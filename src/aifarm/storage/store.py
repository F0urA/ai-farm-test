"""PostgreSQL store. Queue claims use FOR UPDATE SKIP LOCKED."""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from uuid import UUID, uuid4

from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from aifarm.domain.enums import ActualState, DesiredState, TaskStatus
from aifarm.domain.errors import Conflict, NotFound
from aifarm.domain.lifecycle import reconcile_start
from aifarm.domain.schemas import Agent, Approval, Finding, Patch, Service, Skill, Task, Usage

SCHEMA_SQL = (Path(__file__).with_name("schema.sql")).read_text(encoding="utf-8")
# api and worker both migrate and seed at startup. One session lock covers both.
SCHEMA_LOCK = 84261001


def _json(value):
    return Jsonb(value)


_USAGE_SQL = """
SELECT COALESCE(sum(prompt_tokens), 0) AS prompt_tokens,
       COALESCE(sum(completion_tokens), 0) AS completion_tokens,
       COALESCE(sum(cost_micro) FILTER (WHERE cost_known), 0) AS cost_known_micro,
       count(*) FILTER (WHERE NOT cost_known) AS unknown_cost_calls
FROM budget_ledger
"""


def _usage_row(row) -> "Usage":
    from aifarm.domain.schemas import Usage

    unknown = int(row["unknown_cost_calls"] or 0)
    known = int(row["cost_known_micro"] or 0)
    return Usage(
        prompt_tokens=int(row["prompt_tokens"] or 0),
        completion_tokens=int(row["completion_tokens"] or 0),
        cost_known_micro=known,
        unknown_cost_calls=unknown,
        cost_micro=None if unknown else known,
    )


def _loads(value, default):
    """psycopg already decodes jsonb. Only parse a raw JSON document left as text."""

    if value is None:
        return default
    # An empty string is a substring of every string, so `""[:1] in "[{ "` is true.
    if isinstance(value, str) and value.startswith(("{", "[")):
        return json.loads(value)
    return value


class FarmStore:
    def __init__(self, database_url: str, *, min_size: int = 1, max_size: int = 8) -> None:
        self.database_url = database_url
        self.pool = ConnectionPool(
            database_url,
            min_size=min_size,
            max_size=max_size,
            kwargs={"row_factory": dict_row},
            open=True,
        )

    def close(self) -> None:
        self.pool.close()

    @contextmanager
    def tx(self) -> Iterator:
        with self.pool.connection() as conn:
            with conn.transaction():
                yield conn

    def migrate(self) -> None:
        """Apply schema.sql. The lock keeps the api and worker from running DDL together."""

        with self.pool.connection() as conn:
            conn.execute("SELECT pg_advisory_lock(%s)", (SCHEMA_LOCK,))
            try:
                conn.execute(SCHEMA_SQL)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.execute("SELECT pg_advisory_unlock(%s)", (SCHEMA_LOCK,))
                conn.commit()

    def reset(self) -> None:
        """Test helper. Drops rows and restores default flags."""

        with self.tx() as conn:
            conn.execute(
                """
                TRUNCATE conversation_messages, conversations,
                         budget_ledger, audit_events, runtime_logs, approvals, artifacts, patches,
                         findings, task_dependencies, tasks, agent_config_versions,
                         agent_skills, agents, skills, panel_records, services, farm_profiles, control_flags
                RESTART IDENTITY CASCADE
                """
            )
            conn.execute(
                """
                INSERT INTO control_flags (key, value) VALUES
                    ('kill_switch', 'false'),
                    ('global_autonomy', '"assisted"'),
                    ('orchestration_mode', '"auto"'),
                    ('schema_version', '{"version": 1}')
                """
            )

    def get_flag(self, key: str):
        with self.tx() as conn:
            row = conn.execute("SELECT value FROM control_flags WHERE key = %s", (key,)).fetchone()
        if row is None:
            return None
        return _loads(row["value"], None)

    def set_flag(self, key: str, value) -> None:
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO control_flags (key, value, updated_at)
                VALUES (%s, %s, now())
                ON CONFLICT (key) DO UPDATE
                SET value = EXCLUDED.value, updated_at = now()
                """,
                (key, _json(value)),
            )

    def kill_switch(self) -> bool:
        return bool(self.get_flag("kill_switch"))

    def audit(self, actor: str, action: str, entity_type: str, entity_id: str, detail: dict | None = None) -> None:
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO audit_events (id, actor, action, entity_type, entity_id, detail)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (uuid4(), actor, action, entity_type, entity_id, _json(detail or {})),
            )

    def list_audit(self, limit: int = 100) -> list[dict]:
        with self.tx() as conn:
            rows = conn.execute(
                """
                SELECT id, actor, action, entity_type, entity_id, detail, created_at
                FROM audit_events ORDER BY created_at DESC LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return list(rows)

    def append_log(self, level: str, tag: str, text: str) -> None:
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO runtime_logs (id, level, tag, text)
                VALUES (%s, %s, %s, %s)
                """,
                (uuid4(), level, tag, text),
            )

    def list_logs(self, limit: int = 1000) -> list[dict]:
        with self.tx() as conn:
            rows = conn.execute(
                """
                SELECT id, level, tag, text, created_at
                FROM (
                    SELECT id, level, tag, text, created_at
                    FROM runtime_logs
                    ORDER BY created_at DESC, id DESC
                    LIMIT %s
                ) recent
                ORDER BY created_at ASC, id ASC
                """,
                (limit,),
            ).fetchall()
        return list(rows)

    def insert_service(self, service: Service) -> Service:
        with self.tx() as conn:
            row = conn.execute(
                """
                INSERT INTO services (id, name, description, stack, root_path, test_command, analysis_enabled)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    service.id,
                    service.name,
                    service.description,
                    service.stack,
                    service.root_path,
                    _json(service.test_command),
                    service.analysis_enabled,
                ),
            ).fetchone()
        return _service(row)

    def get_service(self, service_id: UUID) -> Service | None:
        with self.tx() as conn:
            row = conn.execute("SELECT * FROM services WHERE id = %s", (service_id,)).fetchone()
        return _service(row) if row else None

    def get_service_by_name(self, name: str) -> Service | None:
        with self.tx() as conn:
            row = conn.execute("SELECT * FROM services WHERE name = %s", (name,)).fetchone()
        return _service(row) if row else None

    def list_services(self) -> list[Service]:
        with self.tx() as conn:
            rows = conn.execute("SELECT * FROM services ORDER BY name").fetchall()
        return [_service(row) for row in rows]

    def save_service(self, service: Service) -> Service:
        with self.tx() as conn:
            row = conn.execute(
                """
                UPDATE services
                SET description = %s, stack = %s, root_path = %s, test_command = %s,
                    analysis_enabled = %s, updated_at = now()
                WHERE id = %s
                RETURNING *
                """,
                (
                    service.description,
                    service.stack,
                    service.root_path,
                    _json(service.test_command),
                    service.analysis_enabled,
                    service.id,
                ),
            ).fetchone()
        return _service(row)

    def insert_agent(self, agent: Agent) -> Agent:
        with self.tx() as conn:
            row = self._insert_agent(conn, agent)
            self._insert_version(conn, row["id"], 1, _agent(row))
        return _agent(row)

    def get_agent(self, agent_id: UUID) -> Agent | None:
        with self.tx() as conn:
            row = conn.execute("SELECT * FROM agents WHERE id = %s", (agent_id,)).fetchone()
        return _agent(row) if row else None

    def list_agents(self, *, include_deleted: bool = False) -> list[Agent]:
        sql = "SELECT * FROM agents"
        if not include_deleted:
            sql += " WHERE deleted_at IS NULL"
        sql += " ORDER BY created_at, name"
        with self.tx() as conn:
            rows = conn.execute(sql).fetchall()
        return [_agent(row) for row in rows]

    def cas_agent_state(
        self,
        agent_id: UUID,
        expected_desired: DesiredState,
        expected_actual: ActualState,
        desired: DesiredState,
        actual: ActualState,
    ) -> Agent | None:
        """Write a lifecycle transition only if nobody else changed the state first."""

        with self.tx() as conn:
            row = conn.execute(
                """
                UPDATE agents
                SET desired_state = %s, actual_state = %s, updated_at = now()
                WHERE id = %s
                  AND desired_state = %s
                  AND actual_state = %s
                  AND deleted_at IS NULL
                RETURNING *
                """,
                (
                    desired.value,
                    actual.value,
                    agent_id,
                    expected_desired.value,
                    expected_actual.value,
                ),
            ).fetchone()
        return _agent(row) if row else None

    def save_agent(self, agent: Agent, *, bump_config: bool = False) -> Agent:
        with self.tx() as conn:
            version = agent.config_version + (1 if bump_config else 0)
            row = conn.execute(
                """
                UPDATE agents SET
                    name = %s, description = %s, desired_state = %s, actual_state = %s,
                    model = %s, fallback_model = %s, system_prompt = %s, tools = %s,
                    permissions = %s, service_ids = %s, accepted_task_types = %s,
                    priority = %s, token_limit = %s, per_call_token_cap = %s,
                    budget_limit_micro = %s, timeout_seconds = %s, max_iterations = %s,
                    max_parallel_tasks = %s, error_policy = %s, autonomy = %s,
                    config_version = %s, deleted_at = %s, updated_at = now()
                WHERE id = %s
                RETURNING *
                """,
                (
                    agent.name,
                    agent.description,
                    agent.desired_state.value,
                    agent.actual_state.value,
                    agent.model,
                    agent.fallback_model,
                    agent.system_prompt,
                    _json(agent.tools),
                    _json(agent.permissions),
                    _json(agent.service_ids),
                    _json(agent.accepted_task_types),
                    agent.priority,
                    agent.token_limit,
                    agent.per_call_token_cap,
                    agent.budget_limit_micro,
                    agent.timeout_seconds,
                    agent.max_iterations,
                    agent.max_parallel_tasks,
                    agent.error_policy,
                    agent.autonomy.value,
                    version,
                    agent.deleted_at,
                    agent.id,
                ),
            ).fetchone()
            saved = _agent(row)
            if bump_config:
                self._insert_version(conn, saved.id, saved.config_version, saved)
        return saved

    def list_config_versions(self, agent_id: UUID) -> list[dict]:
        with self.tx() as conn:
            rows = conn.execute(
                """
                SELECT version, body, created_at FROM agent_config_versions
                WHERE agent_id = %s ORDER BY version
                """,
                (agent_id,),
            ).fetchall()
        return list(rows)

    def agents_by_type(self, type_key: str) -> list[Agent]:
        with self.tx() as conn:
            rows = conn.execute(
                """
                SELECT * FROM agents
                WHERE type_key = %s AND deleted_at IS NULL
                ORDER BY created_at
                """,
                (type_key,),
            ).fetchall()
        return [_agent(row) for row in rows]

    def reconcile_agents(self) -> None:
        with self.tx() as conn:
            rows = conn.execute("SELECT id, desired_state FROM agents WHERE deleted_at IS NULL").fetchall()
            for row in rows:
                actual = reconcile_start(DesiredState(row["desired_state"]))
                conn.execute(
                    "UPDATE agents SET actual_state = %s, updated_at = now() WHERE id = %s",
                    (actual.value, row["id"]),
                )

    def interrupt_inflight(self, reason: str) -> int:
        with self.tx() as conn:
            rows = conn.execute(
                """
                UPDATE tasks
                SET status = 'interrupted', error = %s, finished_at = now(), updated_at = now(),
                    lease_expires_at = NULL
                WHERE status IN ('claimed', 'running')
                RETURNING id
                """,
                (reason,),
            ).fetchall()
        return len(rows)

    def create_task(self, task: Task, depends_on: list[UUID] | None = None) -> Task:
        depends_on = depends_on or []
        if task.idempotency_key:
            existing = self.get_task_by_key(task.idempotency_key)
            if existing is not None:
                return existing
        try:
            with self.tx() as conn:
                row = conn.execute(
                    """
                    INSERT INTO tasks (
                        id, parent_id, service_id, task_type, priority, status, assigned_agent_id,
                        required_capabilities, input, output, evidence, confidence, idempotency_key
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    RETURNING *
                    """,
                    (
                        task.id,
                        task.parent_id,
                        task.service_id,
                        task.task_type,
                        task.priority,
                        task.status.value,
                        task.assigned_agent_id,
                        _json(task.required_capabilities),
                        _json(task.input),
                        _json(task.output),
                        _json(task.evidence),
                        task.confidence,
                        task.idempotency_key,
                    ),
                ).fetchone()
                for dep in depends_on:
                    conn.execute(
                        """
                        INSERT INTO task_dependencies (task_id, depends_on_id)
                        VALUES (%s, %s) ON CONFLICT DO NOTHING
                        """,
                        (task.id, dep),
                    )
        except Exception as exc:
            if task.idempotency_key and "tasks_idempotency_uq" in str(exc):
                found = self.get_task_by_key(task.idempotency_key)
                if found is not None:
                    return found
            raise
        return _task(row)

    def get_task(self, task_id: UUID) -> Task | None:
        with self.tx() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = %s", (task_id,)).fetchone()
        return _task(row) if row else None

    def get_task_by_key(self, key: str) -> Task | None:
        with self.tx() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE idempotency_key = %s", (key,)).fetchone()
        return _task(row) if row else None

    def list_tasks(self) -> list[Task]:
        with self.tx() as conn:
            rows = conn.execute("SELECT * FROM tasks ORDER BY created_at").fetchall()
        return [_task(row) for row in rows]

    def save_task_output(self, task_id: UUID, output: dict) -> None:
        with self.tx() as conn:
            conn.execute(
                "UPDATE tasks SET output = %s, updated_at = now() WHERE id = %s",
                (_json(output), task_id),
            )

    def request_cancel(self, task_id: UUID) -> None:
        with self.tx() as conn:
            conn.execute(
                "UPDATE tasks SET cancel_requested = TRUE, updated_at = now() WHERE id = %s",
                (task_id,),
            )

    def running_task_for_agent(self, agent_id: UUID) -> Task | None:
        with self.tx() as conn:
            row = conn.execute(
                """
                SELECT * FROM tasks
                WHERE assigned_agent_id = %s AND status IN ('claimed', 'running', 'paused')
                ORDER BY started_at DESC NULLS LAST
                LIMIT 1
                """,
                (agent_id,),
            ).fetchone()
        return _task(row) if row else None

    def count_busy(self, agent_id: UUID) -> int:
        with self.tx() as conn:
            row = conn.execute(
                """
                SELECT count(*) AS n FROM tasks
                WHERE assigned_agent_id = %s AND status IN ('claimed', 'running')
                """,
                (agent_id,),
            ).fetchone()
        return int(row["n"])

    def claim_next(self, agent_id: UUID, lease_seconds: int, *, local_busy: int = 0) -> Task | None:
        """Claim one pending task for this agent, or return None. Safe across workers."""

        with self.tx() as conn:
            if self._flag_in_tx(conn, "kill_switch") is True:
                return None
            agent_row = conn.execute(
                "SELECT * FROM agents WHERE id = %s FOR UPDATE",
                (agent_id,),
            ).fetchone()
            if agent_row is None or agent_row["deleted_at"] is not None:
                return None
            if agent_row["desired_state"] != DesiredState.IDLE.value:
                return None
            # IDLE claims the first task. RUNNING claims another only while under max_parallel_tasks.
            if agent_row["actual_state"] not in {ActualState.IDLE.value, ActualState.RUNNING.value}:
                return None
            busy = conn.execute(
                """
                SELECT count(*) AS n FROM tasks
                WHERE assigned_agent_id = %s AND status IN ('claimed', 'running')
                """,
                (agent_id,),
            ).fetchone()
            if int(busy["n"]) + local_busy >= int(agent_row["max_parallel_tasks"]):
                return None
            row = conn.execute(
                """
                WITH next_task AS (
                    SELECT t.id
                    FROM tasks t
                    WHERE t.status = 'pending'
                      AND t.cancel_requested = FALSE
                      AND (t.assigned_agent_id IS NULL OR t.assigned_agent_id = %s)
                      AND t.task_type IN (
                          SELECT jsonb_array_elements_text(%s::jsonb)
                      )
                      AND (
                          t.service_id IS NULL
                          OR EXISTS (
                              SELECT 1 FROM services s
                              WHERE s.id = t.service_id AND s.analysis_enabled = TRUE
                          )
                      )
                      AND (
                          jsonb_array_length(%s::jsonb) = 0
                          OR t.service_id::text IN (
                              SELECT jsonb_array_elements_text(%s::jsonb)
                          )
                      )
                      AND NOT EXISTS (
                          SELECT 1
                          FROM jsonb_array_elements_text(t.required_capabilities) AS cap(value)
                          WHERE cap.value NOT IN (
                              SELECT jsonb_array_elements_text(%s::jsonb)
                              UNION
                              SELECT jsonb_array_elements_text(%s::jsonb)
                          )
                      )
                      AND NOT EXISTS (
                          SELECT 1 FROM task_dependencies d
                          JOIN tasks dep ON dep.id = d.depends_on_id
                          WHERE d.task_id = t.id AND dep.status <> 'succeeded'
                      )
                    ORDER BY t.priority DESC, t.created_at ASC
                    FOR UPDATE OF t SKIP LOCKED
                    LIMIT 1
                )
                UPDATE tasks
                SET status = 'running',
                    assigned_agent_id = %s,
                    started_at = COALESCE(started_at, now()),
                    lease_expires_at = now() + make_interval(secs => %s),
                    updated_at = now()
                WHERE id IN (SELECT id FROM next_task)
                RETURNING *
                """,
                (
                    agent_id,
                    _json(agent_row["accepted_task_types"]),
                    _json(agent_row["service_ids"]),
                    _json(agent_row["service_ids"]),
                    _json(agent_row["accepted_task_types"]),
                    _json(agent_row["permissions"]),
                    agent_id,
                    lease_seconds,
                ),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                """
                UPDATE agents SET actual_state = 'RUNNING', updated_at = now()
                WHERE id = %s AND actual_state = 'IDLE'
                """,
                (agent_id,),
            )
        return _task(row)

    def renew_lease(self, task_id: UUID, lease_seconds: int) -> None:
        with self.tx() as conn:
            conn.execute(
                """
                UPDATE tasks
                SET lease_expires_at = now() + make_interval(secs => %s), updated_at = now()
                WHERE id = %s AND status = 'running'
                """,
                (lease_seconds, task_id),
            )

    def expire_leases(self, local_ids: list[UUID]) -> int:
        with self.tx() as conn:
            rows = conn.execute(
                """
                UPDATE tasks
                SET status = 'interrupted',
                    error = 'lease_expired',
                    finished_at = now(),
                    updated_at = now(),
                    lease_expires_at = NULL
                WHERE status IN ('claimed', 'running')
                  AND lease_expires_at IS NOT NULL
                  AND lease_expires_at < now()
                  AND NOT (id = ANY(%s))
                RETURNING id, assigned_agent_id
                """,
                (local_ids,),
            ).fetchall()
            for row in rows:
                if row["assigned_agent_id"] is not None:
                    conn.execute(
                        """
                        UPDATE agents SET actual_state = 'IDLE', updated_at = now()
                        WHERE id = %s AND actual_state = 'RUNNING' AND desired_state = 'IDLE'
                        """,
                        (row["assigned_agent_id"],),
                    )
        return len(rows)

    def finish_task(
        self,
        task_id: UUID,
        *,
        status: TaskStatus,
        output: dict,
        error: str | None = None,
        confidence: float | None = None,
        evidence: list | None = None,
    ) -> bool:
        """Close a live task. Token totals stay on the ledger path in add_usage."""

        with self.tx() as conn:
            row = conn.execute(
                """
                UPDATE tasks SET
                    status = %s,
                    output = %s,
                    error = %s,
                    confidence = COALESCE(%s, confidence),
                    evidence = CASE WHEN %s::jsonb = '[]'::jsonb THEN evidence ELSE %s::jsonb END,
                    finished_at = CASE
                        WHEN %s IN ('succeeded', 'failed', 'cancelled', 'interrupted') THEN now()
                        ELSE finished_at
                    END,
                    lease_expires_at = NULL,
                    updated_at = now()
                WHERE id = %s AND status IN ('pending', 'awaiting_approval', 'claimed', 'running', 'paused')
                RETURNING id
                """,
                (
                    status.value,
                    _json(output),
                    error,
                    confidence,
                    _json(evidence or []),
                    _json(evidence or []),
                    status.value,
                    task_id,
                ),
            ).fetchone()
        return row is not None

    def set_task_status(self, task_id: UUID, status: TaskStatus, *, assigned_agent_id: UUID | None = None) -> Task | None:
        with self.tx() as conn:
            if assigned_agent_id is None:
                row = conn.execute(
                    """
                    UPDATE tasks
                    SET status = %s, assigned_agent_id = NULL, lease_expires_at = NULL,
                        cancel_requested = FALSE, updated_at = now()
                    WHERE id = %s
                    RETURNING *
                    """,
                    (status.value, task_id),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    UPDATE tasks
                    SET status = %s, assigned_agent_id = %s, lease_expires_at = NULL,
                        cancel_requested = FALSE, updated_at = now()
                    WHERE id = %s
                    RETURNING *
                    """,
                    (status.value, assigned_agent_id, task_id),
                ).fetchone()
        return _task(row) if row else None

    def insert_finding(self, finding: Finding) -> Finding:
        with self.tx() as conn:
            row = conn.execute(
                """
                INSERT INTO findings (
                    id, task_id, service_id, status, location, root_cause, evidence,
                    severity, confidence, recommendation
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    finding.id,
                    finding.task_id,
                    finding.service_id,
                    finding.status.value,
                    finding.location,
                    finding.root_cause,
                    finding.evidence,
                    finding.severity,
                    finding.confidence,
                    finding.recommendation,
                ),
            ).fetchone()
        return _finding(row)

    def list_findings(self) -> list[Finding]:
        with self.tx() as conn:
            rows = conn.execute("SELECT * FROM findings ORDER BY created_at").fetchall()
        return [_finding(row) for row in rows]

    def insert_patch(self, patch: Patch) -> Patch:
        with self.tx() as conn:
            row = conn.execute(
                """
                INSERT INTO patches (
                    id, finding_id, task_id, service_id, worktree_path, diff, status, validation_report
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    patch.id,
                    patch.finding_id,
                    patch.task_id,
                    patch.service_id,
                    patch.worktree_path,
                    patch.diff,
                    patch.status.value,
                    patch.validation_report,
                ),
            ).fetchone()
        return _patch(row)

    def save_patch(self, patch: Patch) -> Patch:
        with self.tx() as conn:
            row = conn.execute(
                """
                UPDATE patches
                SET diff = %s, status = %s, validation_report = %s, updated_at = now()
                WHERE id = %s
                RETURNING *
                """,
                (patch.diff, patch.status.value, patch.validation_report, patch.id),
            ).fetchone()
        return _patch(row)

    def list_patches(self) -> list[Patch]:
        with self.tx() as conn:
            rows = conn.execute("SELECT * FROM patches ORDER BY created_at").fetchall()
        return [_patch(row) for row in rows]

    def get_patch(self, patch_id: UUID) -> Patch | None:
        with self.tx() as conn:
            row = conn.execute("SELECT * FROM patches WHERE id = %s", (patch_id,)).fetchone()
        return _patch(row) if row else None

    def add_artifact(self, task_id: UUID, name: str, path: str, media_type: str = "text/plain") -> UUID:
        artifact_id = uuid4()
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO artifacts (id, task_id, name, path, media_type)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (artifact_id, task_id, name, path, media_type),
            )
        return artifact_id

    def insert_approval(self, approval: Approval) -> Approval:
        with self.tx() as conn:
            row = conn.execute(
                """
                INSERT INTO approvals (id, task_id, status, reason)
                VALUES (%s, %s, %s, %s)
                RETURNING *
                """,
                (approval.id, approval.task_id, approval.status, approval.reason),
            ).fetchone()
        return _approval(row)

    def get_approval(self, approval_id: UUID) -> Approval | None:
        with self.tx() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE id = %s", (approval_id,)).fetchone()
        return _approval(row) if row else None

    def list_approvals(self) -> list[Approval]:
        with self.tx() as conn:
            rows = conn.execute("SELECT * FROM approvals ORDER BY created_at").fetchall()
        return [_approval(row) for row in rows]

    def save_approval(self, approval: Approval) -> Approval:
        with self.tx() as conn:
            row = conn.execute(
                """
                UPDATE approvals
                SET status = %s, reason = %s, decided_at = now()
                WHERE id = %s
                RETURNING *
                """,
                (approval.status, approval.reason, approval.id),
            ).fetchone()
        return _approval(row)

    def add_usage(
        self,
        *,
        agent_id: UUID | None,
        task_id: UUID | None,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        cost_micro: int | None = None,
        source: str = "task",
    ) -> None:
        """cost_micro None means the provider did not return a price. It is not stored as zero."""

        known = cost_micro is not None
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO budget_ledger (
                    id, agent_id, task_id, model, prompt_tokens, completion_tokens, cost_micro, cost_known, source
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (uuid4(), agent_id, task_id, model, prompt_tokens, completion_tokens, cost_micro, known, source),
            )
            if task_id is None:
                return
            if known:
                conn.execute(
                    """
                    UPDATE tasks
                    SET prompt_tokens = prompt_tokens + %s,
                        completion_tokens = completion_tokens + %s,
                        cost_micro = cost_micro + %s,
                        updated_at = now()
                    WHERE id = %s
                    """,
                    (prompt_tokens, completion_tokens, cost_micro, task_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE tasks
                    SET prompt_tokens = prompt_tokens + %s,
                        completion_tokens = completion_tokens + %s,
                        updated_at = now()
                    WHERE id = %s
                    """,
                    (prompt_tokens, completion_tokens, task_id),
                )

    def usage_for_agent(self, agent_id: UUID) -> Usage:
        return self._usage("agent_id", agent_id)

    def usage_for_task(self, task_id: UUID) -> Usage:
        return self._usage("task_id", task_id)

    def usage_for_farm(self) -> Usage:
        with self.tx() as conn:
            row = conn.execute(_USAGE_SQL).fetchone()
        return _usage_row(row)

    def usage_report(self) -> dict:
        """Totals an operator can read. Unknown prices stay null, not zero."""

        return {
            "farm": self.usage_for_farm().model_dump(),
            "tasks": self._usage_where("source = 'task' OR source IS NULL"),
            "dialogue": self._usage_where("source = 'dialogue'"),
            "by_agent": self._usage_grouped("agent_id"),
            "by_model": self._usage_grouped("model"),
            "by_task": self._usage_grouped("task_id"),
        }

    def _usage_where(self, clause: str) -> dict:
        with self.tx() as conn:
            row = conn.execute(
                f"""
                SELECT COALESCE(sum(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(sum(completion_tokens), 0) AS completion_tokens,
                       COALESCE(sum(cost_micro) FILTER (WHERE cost_known), 0) AS cost_known_micro,
                       count(*) FILTER (WHERE NOT cost_known) AS unknown_cost_calls,
                       count(*) AS calls
                FROM budget_ledger
                WHERE {clause}
                """
            ).fetchone()
        usage = _usage_row(row)
        body = usage.model_dump()
        body["calls"] = int(row["calls"] or 0)
        return body

    def _usage_grouped(self, column: str) -> list[dict]:
        if column not in {"agent_id", "model", "task_id"}:
            raise ValueError(column)
        with self.tx() as conn:
            rows = conn.execute(
                f"""
                SELECT {column} AS bucket,
                       COALESCE(sum(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(sum(completion_tokens), 0) AS completion_tokens,
                       COALESCE(sum(cost_micro) FILTER (WHERE cost_known), 0) AS cost_known_micro,
                       count(*) FILTER (WHERE NOT cost_known) AS unknown_cost_calls
                FROM budget_ledger
                GROUP BY {column}
                ORDER BY {column}
                """
            ).fetchall()
        report = []
        for row in rows:
            usage = _usage_row(row)
            bucket = row["bucket"]
            report.append({"key": None if bucket is None else str(bucket), **usage.model_dump()})
        return report

    def upsert_profile(self, name: str, body: dict) -> None:
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO farm_profiles (name, body) VALUES (%s, %s)
                ON CONFLICT (name) DO UPDATE SET body = EXCLUDED.body, updated_at = now()
                """,
                (name, _json(body)),
            )

    def list_profiles(self) -> list[dict]:
        with self.tx() as conn:
            rows = conn.execute("SELECT name, body FROM farm_profiles ORDER BY name").fetchall()
        return [{"name": row["name"], "body": _loads(row["body"], {})} for row in rows]

    def list_skills(self) -> list[Skill]:
        with self.tx() as conn:
            rows = conn.execute(
                """
                SELECT s.*,
                       COALESCE(array_agg(a.agent_id) FILTER (WHERE a.agent_id IS NOT NULL), ARRAY[]::uuid[]) AS agent_ids
                FROM skills s
                LEFT JOIN agent_skills a ON a.skill_id = s.id
                GROUP BY s.id
                ORDER BY s.name
                """
            ).fetchall()
        return [_skill(row) for row in rows]

    def get_skill(self, skill_id: UUID) -> Skill | None:
        with self.tx() as conn:
            row = conn.execute(
                """
                SELECT s.*,
                       COALESCE(array_agg(a.agent_id) FILTER (WHERE a.agent_id IS NOT NULL), ARRAY[]::uuid[]) AS agent_ids
                FROM skills s
                LEFT JOIN agent_skills a ON a.skill_id = s.id
                WHERE s.id = %s
                GROUP BY s.id
                """,
                (skill_id,),
            ).fetchone()
        return _skill(row) if row else None

    def insert_skill(self, skill: Skill) -> Skill:
        try:
            with self.tx() as conn:
                row = conn.execute(
                    """
                    INSERT INTO skills (id, name, description, body)
                    VALUES (%s, %s, %s, %s)
                    RETURNING *
                    """,
                    (skill.id, skill.name, skill.description, skill.body),
                ).fetchone()
        except UniqueViolation as exc:
            raise Conflict(f"skill name already exists: {skill.name}") from exc
        return _skill({**row, "agent_ids": []})

    def save_skill(self, skill: Skill) -> Skill:
        try:
            with self.tx() as conn:
                row = conn.execute(
                    """
                    UPDATE skills
                    SET name = %s, description = %s, body = %s, updated_at = now()
                    WHERE id = %s
                    RETURNING *
                    """,
                    (skill.name, skill.description, skill.body, skill.id),
                ).fetchone()
        except UniqueViolation as exc:
            raise Conflict(f"skill name already exists: {skill.name}") from exc
        if row is None:
            raise NotFound(str(skill.id))
        saved = self.get_skill(skill.id)
        if saved is None:
            raise NotFound(str(skill.id))
        return saved

    def delete_skill(self, skill_id: UUID) -> None:
        with self.tx() as conn:
            row = conn.execute("DELETE FROM skills WHERE id = %s RETURNING id", (skill_id,)).fetchone()
        if row is None:
            raise NotFound(str(skill_id))

    def set_skill_agents(self, skill_id: UUID, agent_ids: list[UUID]) -> Skill:
        unique = list(dict.fromkeys(agent_ids))
        with self.tx() as conn:
            skill = conn.execute("SELECT id FROM skills WHERE id = %s", (skill_id,)).fetchone()
            if skill is None:
                raise NotFound(str(skill_id))
            if unique:
                rows = conn.execute(
                    "SELECT id FROM agents WHERE id = ANY(%s) AND deleted_at IS NULL",
                    (unique,),
                ).fetchall()
                found = {row["id"] for row in rows}
                missing = [str(item) for item in unique if item not in found]
                if missing:
                    raise NotFound("unknown agents: " + ", ".join(missing))
            conn.execute("DELETE FROM agent_skills WHERE skill_id = %s", (skill_id,))
            for agent_id in unique:
                conn.execute(
                    "INSERT INTO agent_skills (agent_id, skill_id) VALUES (%s, %s)",
                    (agent_id, skill_id),
                )
        saved = self.get_skill(skill_id)
        if saved is None:
            raise NotFound(str(skill_id))
        return saved

    def skill_bodies_for_agent(self, agent_id: UUID) -> list[str]:
        with self.tx() as conn:
            rows = conn.execute(
                """
                SELECT s.body
                FROM skills s
                JOIN agent_skills a ON a.skill_id = s.id
                WHERE a.agent_id = %s
                ORDER BY s.name
                """,
                (agent_id,),
            ).fetchall()
        return [str(row["body"]) for row in rows]

    def list_panel_records(self, kind: str) -> list[dict]:
        with self.tx() as conn:
            rows = conn.execute(
                "SELECT * FROM panel_records WHERE kind = %s ORDER BY name, created_at",
                (kind,),
            ).fetchall()
        return [_panel_record(row) for row in rows]

    def get_panel_record(self, record_id: UUID) -> dict | None:
        with self.tx() as conn:
            row = conn.execute("SELECT * FROM panel_records WHERE id = %s", (record_id,)).fetchone()
        return _panel_record(row) if row else None

    def insert_panel_record(self, record_id: UUID, kind: str, name: str, body: dict) -> dict:
        with self.tx() as conn:
            row = conn.execute(
                """
                INSERT INTO panel_records (id, kind, name, body)
                VALUES (%s, %s, %s, %s)
                RETURNING *
                """,
                (record_id, kind, name, _json(body)),
            ).fetchone()
        return _panel_record(row)

    def save_panel_record(self, record_id: UUID, name: str, body: dict) -> dict:
        with self.tx() as conn:
            row = conn.execute(
                """
                UPDATE panel_records
                SET name = %s, body = %s, updated_at = now()
                WHERE id = %s
                RETURNING *
                """,
                (name, _json(body), record_id),
            ).fetchone()
        if row is None:
            raise NotFound(str(record_id))
        return _panel_record(row)

    def delete_panel_record(self, record_id: UUID) -> None:
        with self.tx() as conn:
            row = conn.execute("DELETE FROM panel_records WHERE id = %s RETURNING id", (record_id,)).fetchone()
        if row is None:
            raise NotFound(str(record_id))

    def overview(self, days: int = 30) -> dict:
        """Operator totals for the dashboard. Traffic is not collected here."""

        if days not in {7, 30, 90, 180, 365}:
            days = 30
        with self.tx() as conn:
            task_counts = conn.execute("SELECT status, count(*) AS n FROM tasks GROUP BY status").fetchall()
            tasks = conn.execute(
                """
                SELECT id, task_type, status, error, prompt_tokens, completion_tokens,
                       assigned_agent_id, created_at, updated_at
                FROM tasks
                ORDER BY updated_at DESC
                LIMIT 12
                """
            ).fetchall()
            finding_counts = conn.execute(
                """
                SELECT lower(severity) AS severity, count(*) AS n
                FROM findings
                WHERE status = 'confirmed'
                GROUP BY lower(severity)
                """
            ).fetchall()
            findings = conn.execute(
                """
                SELECT id, severity, location, root_cause, created_at
                FROM findings
                WHERE status = 'confirmed'
                ORDER BY created_at DESC
                LIMIT 8
                """
            ).fetchall()
            services = conn.execute("SELECT id, name, stack FROM services ORDER BY name").fetchall()
            by_model = conn.execute(
                """
                SELECT model,
                       COALESCE(sum(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(sum(completion_tokens), 0) AS completion_tokens,
                       count(*) AS calls
                FROM budget_ledger
                GROUP BY model
                ORDER BY model
                """
            ).fetchall()
            series = conn.execute(
                """
                SELECT to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD') AS day,
                       model,
                       COALESCE(sum(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(sum(completion_tokens), 0) AS completion_tokens
                FROM budget_ledger
                WHERE created_at >= now() - make_interval(days => %s)
                GROUP BY 1, 2
                ORDER BY 1, 2
                """,
                (days,),
            ).fetchall()
            activity = conn.execute(
                """
                SELECT id, actor, action, entity_type, entity_id, created_at
                FROM audit_events
                ORDER BY created_at DESC
                LIMIT 30
                """
            ).fetchall()
            pending = conn.execute(
                "SELECT count(*) AS n FROM approvals WHERE status = 'pending'"
            ).fetchone()
        counts = {row["status"]: int(row["n"]) for row in task_counts}
        severities = {row["severity"]: int(row["n"]) for row in finding_counts}
        return {
            "days": days,
            "tasks": {
                "total": sum(counts.values()),
                "running": counts.get("running", 0) + counts.get("claimed", 0),
                "paused": counts.get("paused", 0),
                "succeeded": counts.get("succeeded", 0),
                "by_status": counts,
                "recent": [_task_brief(row) for row in tasks],
            },
            "findings": {
                "confirmed": sum(severities.values()),
                "critical": severities.get("critical", 0),
                "high": severities.get("high", 0),
                "medium": severities.get("medium", 0),
                "low": severities.get("low", 0),
                "recent": [_finding_brief(row) for row in findings],
            },
            "services": {
                "count": len(services),
                "items": [
                    {"id": str(row["id"]), "name": row["name"], "stack": row["stack"] or ""}
                    for row in services
                ],
            },
            "tokens": {
                "prompt": sum(int(row["prompt_tokens"]) for row in by_model),
                "completion": sum(int(row["completion_tokens"]) for row in by_model),
                "by_model": [
                    {
                        "model": row["model"],
                        "prompt_tokens": int(row["prompt_tokens"]),
                        "completion_tokens": int(row["completion_tokens"]),
                        "calls": int(row["calls"]),
                    }
                    for row in by_model
                ],
                "series": [
                    {
                        "day": row["day"],
                        "model": row["model"],
                        "prompt_tokens": int(row["prompt_tokens"]),
                        "completion_tokens": int(row["completion_tokens"]),
                    }
                    for row in series
                ],
            },
            "activity": [
                {
                    "id": str(row["id"]),
                    "actor": row["actor"],
                    "action": row["action"],
                    "entity_type": row["entity_type"],
                    "entity_id": row["entity_id"],
                    "created_at": row["created_at"],
                }
                for row in activity
            ],
            "pending_approvals": int(pending["n"] if pending else 0),
        }

    def list_conversations(self) -> list[dict]:
        with self.tx() as conn:
            rows = conn.execute(
                _CONVERSATION_SQL + " ORDER BY c.pinned_at IS NULL, c.pinned_at DESC, c.updated_at DESC"
            ).fetchall()
        return [_conversation(row) for row in rows]

    def get_conversation(self, conversation_id: UUID) -> dict | None:
        with self.tx() as conn:
            row = conn.execute(_CONVERSATION_SQL + " WHERE c.id = %s", (conversation_id,)).fetchone()
        return _conversation(row) if row else None

    def insert_conversation(self, conversation_id: UUID, agent_id: UUID, title: str) -> dict:
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO conversations (id, agent_id, title)
                VALUES (%s, %s, %s)
                """,
                (conversation_id, agent_id, title),
            )
        saved = self.get_conversation(conversation_id)
        if saved is None:
            raise NotFound(str(conversation_id))
        return saved

    def save_conversation(
        self,
        conversation_id: UUID,
        *,
        title: str | None = None,
        pinned: bool | None = None,
    ) -> dict:
        current = self.get_conversation(conversation_id)
        if current is None:
            raise NotFound(str(conversation_id))
        new_title = current["title"] if title is None else title
        with self.tx() as conn:
            conn.execute(
                """
                UPDATE conversations
                SET title = %s,
                    pinned_at = CASE
                        WHEN %s::boolean IS NULL THEN pinned_at
                        WHEN %s::boolean THEN COALESCE(pinned_at, now())
                        ELSE NULL
                    END
                WHERE id = %s
                """,
                (new_title, pinned, pinned, conversation_id),
            )
        saved = self.get_conversation(conversation_id)
        if saved is None:
            raise NotFound(str(conversation_id))
        return saved

    def delete_conversation(self, conversation_id: UUID) -> None:
        with self.tx() as conn:
            row = conn.execute(
                "DELETE FROM conversations WHERE id = %s RETURNING id",
                (conversation_id,),
            ).fetchone()
        if row is None:
            raise NotFound(str(conversation_id))

    def list_messages(self, conversation_id: UUID) -> list[dict]:
        if self.get_conversation(conversation_id) is None:
            raise NotFound(str(conversation_id))
        with self.tx() as conn:
            rows = conn.execute(
                """
                SELECT * FROM conversation_messages
                WHERE conversation_id = %s
                ORDER BY created_at, id
                """,
                (conversation_id,),
            ).fetchall()
        return [_message(row) for row in rows]

    def insert_message(
        self,
        conversation_id: UUID,
        *,
        role: str,
        content: str,
        model: str = "",
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> dict:
        message_id = uuid4()
        with self.tx() as conn:
            parent = conn.execute("SELECT id FROM conversations WHERE id = %s", (conversation_id,)).fetchone()
            if parent is None:
                raise NotFound(str(conversation_id))
            row = conn.execute(
                """
                INSERT INTO conversation_messages (
                    id, conversation_id, role, content, model, prompt_tokens, completion_tokens
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (message_id, conversation_id, role, content, model, prompt_tokens, completion_tokens),
            ).fetchone()
            conn.execute(
                "UPDATE conversations SET updated_at = now() WHERE id = %s",
                (conversation_id,),
            )
        return _message(row)

    def get_profile(self, name: str) -> dict | None:
        with self.tx() as conn:
            row = conn.execute("SELECT body FROM farm_profiles WHERE name = %s", (name,)).fetchone()
        if row is None:
            return None
        return _loads(row["body"], {})

    def _usage(self, column: str, value: UUID) -> Usage:
        if column not in {"agent_id", "task_id"}:
            raise ValueError(column)
        with self.tx() as conn:
            row = conn.execute(
                f"""
                SELECT COALESCE(sum(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(sum(completion_tokens), 0) AS completion_tokens,
                       COALESCE(sum(cost_micro) FILTER (WHERE cost_known), 0) AS cost_known_micro,
                       count(*) FILTER (WHERE NOT cost_known) AS unknown_cost_calls
                FROM budget_ledger WHERE {column} = %s
                """,
                (value,),
            ).fetchone()
        return _usage_row(row)

    def _flag_in_tx(self, conn, key: str):
        row = conn.execute("SELECT value FROM control_flags WHERE key = %s", (key,)).fetchone()
        if row is None:
            return None
        return _loads(row["value"], None)

    def _insert_agent(self, conn, agent: Agent) -> dict:
        return conn.execute(
            """
            INSERT INTO agents (
                id, name, type_key, description, desired_state, actual_state, model, fallback_model,
                system_prompt, tools, permissions, service_ids, accepted_task_types, priority,
                token_limit, per_call_token_cap, budget_limit_micro, timeout_seconds, max_iterations,
                max_parallel_tasks, error_policy, autonomy, config_version, is_template
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            RETURNING *
            """,
            (
                agent.id,
                agent.name,
                agent.type_key,
                agent.description,
                agent.desired_state.value,
                agent.actual_state.value,
                agent.model,
                agent.fallback_model,
                agent.system_prompt,
                _json(agent.tools),
                _json(agent.permissions),
                _json(agent.service_ids),
                _json(agent.accepted_task_types),
                agent.priority,
                agent.token_limit,
                agent.per_call_token_cap,
                agent.budget_limit_micro,
                agent.timeout_seconds,
                agent.max_iterations,
                agent.max_parallel_tasks,
                agent.error_policy,
                agent.autonomy.value,
                agent.config_version,
                agent.is_template,
            ),
        ).fetchone()

    def _insert_version(self, conn, agent_id: UUID, version: int, agent: Agent) -> None:
        conn.execute(
            """
            INSERT INTO agent_config_versions (id, agent_id, version, body)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (agent_id, version) DO NOTHING
            """,
            (uuid4(), agent_id, version, _json(agent.model_dump(mode="json"))),
        )


def _agent(row: dict) -> Agent:
    data = dict(row)
    for key in ("tools", "permissions", "service_ids", "accepted_task_types"):
        data[key] = _loads(data[key], [])
    return Agent.model_validate(data)


def _service(row: dict) -> Service:
    data = dict(row)
    data["test_command"] = _loads(data["test_command"], [])
    return Service.model_validate(data)


def _task(row: dict) -> Task:
    data = dict(row)
    data["required_capabilities"] = _loads(data["required_capabilities"], [])
    data["input"] = _loads(data["input"], {})
    data["output"] = _loads(data["output"], {})
    data["evidence"] = _loads(data["evidence"], [])
    return Task.model_validate(data)


def _finding(row: dict) -> Finding:
    return Finding.model_validate(dict(row))


def _panel_record(row: dict) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "name": row["name"],
        "body": _loads(row["body"], {}),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _skill(row: dict) -> Skill:
    data = dict(row)
    data["agent_ids"] = list(data.get("agent_ids") or [])
    return Skill.model_validate(data)


def _patch(row: dict) -> Patch:
    return Patch.model_validate(dict(row))


def _approval(row: dict) -> Approval:
    return Approval.model_validate(dict(row))


_CONVERSATION_SQL = """
SELECT c.id, c.agent_id, c.title, c.pinned_at, c.created_at, c.updated_at,
       a.name AS agent_name, a.type_key AS agent_key,
       COALESCE((
           SELECT left(m.content, 180)
           FROM conversation_messages m
           WHERE m.conversation_id = c.id
           ORDER BY m.created_at DESC, m.id DESC
           LIMIT 1
       ), '') AS preview
FROM conversations c
JOIN agents a ON a.id = c.agent_id
"""


def _task_brief(row: dict) -> dict:
    error = row["error"] or ""
    return {
        "id": str(row["id"]),
        "task_type": row["task_type"],
        "status": row["status"],
        "error": error[:300],
        "prompt_tokens": int(row["prompt_tokens"] or 0),
        "completion_tokens": int(row["completion_tokens"] or 0),
        "assigned_agent_id": None if row["assigned_agent_id"] is None else str(row["assigned_agent_id"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _finding_brief(row: dict) -> dict:
    return {
        "id": str(row["id"]),
        "severity": row["severity"],
        "location": row["location"],
        "root_cause": row["root_cause"],
        "created_at": row["created_at"],
    }


def _conversation(row: dict) -> dict:
    return {
        "id": row["id"],
        "agent_id": row["agent_id"],
        "agent_name": row["agent_name"],
        "agent_key": row["agent_key"],
        "title": row["title"] or "",
        "pinned": row["pinned_at"] is not None,
        "pinned_at": row["pinned_at"],
        "preview": row["preview"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _message(row: dict) -> dict:
    return {
        "id": row["id"],
        "conversation_id": row["conversation_id"],
        "role": row["role"],
        "content": row["content"],
        "model": row["model"] or "",
        "prompt_tokens": int(row["prompt_tokens"] or 0),
        "completion_tokens": int(row["completion_tokens"] or 0),
        "created_at": row["created_at"],
    }

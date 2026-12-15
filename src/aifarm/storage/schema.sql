CREATE TABLE IF NOT EXISTS services (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    stack TEXT NOT NULL DEFAULT '',
    root_path TEXT NOT NULL,
    test_command JSONB NOT NULL DEFAULT '[]'::jsonb,
    analysis_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS agents (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL,
    type_key TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    desired_state TEXT NOT NULL,
    actual_state TEXT NOT NULL,
    model TEXT NOT NULL,
    fallback_model TEXT,
    system_prompt TEXT NOT NULL,
    tools JSONB NOT NULL DEFAULT '[]'::jsonb,
    permissions JSONB NOT NULL DEFAULT '[]'::jsonb,
    service_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    accepted_task_types JSONB NOT NULL DEFAULT '[]'::jsonb,
    priority INTEGER NOT NULL DEFAULT 0,
    token_limit INTEGER NOT NULL,
    per_call_token_cap INTEGER NOT NULL DEFAULT 2048,
    budget_limit_micro BIGINT NOT NULL DEFAULT 0,
    timeout_seconds INTEGER NOT NULL,
    max_iterations INTEGER NOT NULL,
    max_parallel_tasks INTEGER NOT NULL DEFAULT 1,
    error_policy TEXT NOT NULL DEFAULT 'fail_task',
    autonomy TEXT NOT NULL DEFAULT 'assisted',
    config_version INTEGER NOT NULL DEFAULT 1,
    is_template BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ,
    CONSTRAINT agents_desired_chk CHECK (desired_state IN ('DISABLED', 'IDLE', 'PAUSED', 'DRAINING')),
    CONSTRAINT agents_actual_chk CHECK (actual_state IN (
        'DISABLED', 'STARTING', 'IDLE', 'RUNNING', 'PAUSING', 'PAUSED',
        'DRAINING', 'STOPPING', 'ERROR', 'OFFLINE'
    )),
    CONSTRAINT agents_autonomy_chk CHECK (autonomy IN ('advisory', 'assisted', 'supervised'))
);

CREATE TABLE IF NOT EXISTS agent_config_versions (
    id UUID PRIMARY KEY,
    agent_id UUID NOT NULL REFERENCES agents(id),
    version INTEGER NOT NULL,
    body JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (agent_id, version)
);

CREATE TABLE IF NOT EXISTS farm_profiles (
    name TEXT PRIMARY KEY,
    body JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tasks (
    id UUID PRIMARY KEY,
    parent_id UUID REFERENCES tasks(id),
    service_id UUID REFERENCES services(id),
    task_type TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    assigned_agent_id UUID REFERENCES agents(id),
    required_capabilities JSONB NOT NULL DEFAULT '[]'::jsonb,
    input JSONB NOT NULL DEFAULT '{}'::jsonb,
    output JSONB NOT NULL DEFAULT '{}'::jsonb,
    evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    confidence DOUBLE PRECISION,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    cost_micro BIGINT NOT NULL DEFAULT 0,
    cancel_requested BOOLEAN NOT NULL DEFAULT FALSE,
    idempotency_key TEXT,
    lease_expires_at TIMESTAMPTZ,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT tasks_status_chk CHECK (status IN (
        'pending', 'awaiting_approval', 'claimed', 'running', 'paused',
        'succeeded', 'failed', 'cancelled', 'interrupted'
    ))
);

CREATE UNIQUE INDEX IF NOT EXISTS tasks_idempotency_uq
    ON tasks (idempotency_key) WHERE idempotency_key IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS agents_template_type_uq
    ON agents (type_key)
    WHERE is_template = TRUE AND deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS tasks_claim_idx
    ON tasks (status, priority DESC, created_at);

CREATE TABLE IF NOT EXISTS task_dependencies (
    task_id UUID NOT NULL REFERENCES tasks(id),
    depends_on_id UUID NOT NULL REFERENCES tasks(id),
    PRIMARY KEY (task_id, depends_on_id)
);

CREATE TABLE IF NOT EXISTS findings (
    id UUID PRIMARY KEY,
    task_id UUID NOT NULL REFERENCES tasks(id),
    service_id UUID NOT NULL REFERENCES services(id),
    status TEXT NOT NULL,
    location TEXT NOT NULL,
    root_cause TEXT NOT NULL,
    evidence TEXT NOT NULL,
    severity TEXT NOT NULL,
    confidence DOUBLE PRECISION NOT NULL,
    recommendation TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT findings_status_chk CHECK (status IN ('hypothesis', 'confirmed', 'rejected'))
);

CREATE TABLE IF NOT EXISTS patches (
    id UUID PRIMARY KEY,
    finding_id UUID REFERENCES findings(id),
    task_id UUID NOT NULL REFERENCES tasks(id),
    service_id UUID NOT NULL REFERENCES services(id),
    worktree_path TEXT NOT NULL,
    diff TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    validation_report TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT patches_status_chk CHECK (status IN ('draft', 'validated', 'rejected'))
);

CREATE TABLE IF NOT EXISTS artifacts (
    id UUID PRIMARY KEY,
    task_id UUID REFERENCES tasks(id),
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    media_type TEXT NOT NULL DEFAULT 'text/plain',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS approvals (
    id UUID PRIMARY KEY,
    task_id UUID NOT NULL REFERENCES tasks(id),
    status TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at TIMESTAMPTZ,
    CONSTRAINT approvals_status_chk CHECK (status IN ('pending', 'approved', 'rejected'))
);

CREATE TABLE IF NOT EXISTS budget_ledger (
    id UUID PRIMARY KEY,
    agent_id UUID REFERENCES agents(id),
    task_id UUID REFERENCES tasks(id),
    model TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    cost_micro BIGINT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_events (
    id UUID PRIMARY KEY,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    detail JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runtime_logs (
    id UUID PRIMARY KEY,
    level TEXT NOT NULL,
    tag TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT runtime_logs_level_chk CHECK (level IN ('info', 'warn', 'error'))
);

CREATE INDEX IF NOT EXISTS runtime_logs_created_idx ON runtime_logs (created_at, id);

CREATE TABLE IF NOT EXISTS control_flags (
    key TEXT PRIMARY KEY,
    value JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO control_flags (key, value) VALUES
    ('kill_switch', 'false'),
    ('global_autonomy', '"assisted"'),
    ('orchestration_mode', '"auto"'),
    ('schema_version', '{"version": 1}')
ON CONFLICT (key) DO NOTHING;

ALTER TABLE budget_ledger ADD COLUMN IF NOT EXISTS cost_known BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE budget_ledger ALTER COLUMN cost_micro DROP NOT NULL;
ALTER TABLE budget_ledger ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'task';

CREATE TABLE IF NOT EXISTS skills (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS agent_skills (
    agent_id UUID NOT NULL REFERENCES agents(id),
    skill_id UUID NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    PRIMARY KEY (agent_id, skill_id)
);

CREATE INDEX IF NOT EXISTS agent_skills_skill_idx ON agent_skills (skill_id);

CREATE TABLE IF NOT EXISTS panel_records (
    id UUID PRIMARY KEY,
    kind TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    body JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT panel_records_kind_chk CHECK (kind IN ('llm_profile', 'llm_setting', 'mcp_server', 'custom_tool'))
);

CREATE UNIQUE INDEX IF NOT EXISTS panel_records_setting_uq ON panel_records (kind, name)
    WHERE kind = 'llm_setting';

CREATE TABLE IF NOT EXISTS conversations (
    id UUID PRIMARY KEY,
    agent_id UUID NOT NULL REFERENCES agents(id),
    title TEXT NOT NULL DEFAULT '',
    pinned_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS conversations_updated_idx ON conversations (updated_at DESC);

CREATE TABLE IF NOT EXISTS conversation_messages (
    id UUID PRIMARY KEY,
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT conversation_messages_role_chk CHECK (role IN ('user', 'assistant'))
);

CREATE INDEX IF NOT EXISTS conversation_messages_conv_idx
    ON conversation_messages (conversation_id, created_at);

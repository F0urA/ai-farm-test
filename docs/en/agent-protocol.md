# Task protocol

Exchange is structured. Free model text is not itself a command. The runner looks for one JSON object with an `action` field.

## Task

`id`, `parent_id`, `service_id`, `task_type`, `priority`, `status`, `assigned_agent_id`, `required_capabilities`, `input`, `output`, `evidence`, `confidence`, `prompt_tokens`, `completion_tokens`, `cost_micro`, `cancel_requested`, `idempotency_key`, `lease_expires_at`, `error`, `created_at`, `started_at`, `finished_at`.

Statuses: `pending`, `awaiting_approval`, `claimed` (the schema allows it; leasing sets `running` immediately), `running`, `paused`, `succeeded`, `failed`, `cancelled`, `interrupted`.

## Model actions

- `{"action":"tool","name":"read_file","arguments":{"path":"app/records.py"}}` — the name must be in the agent's tool list.
- `{"action":"write_file","path":"app/records.py","content":"..."}` — only with `workspace:write` and autonomy other than `advisory`.
- `{"action":"final","finding":{...}}` — a finding with status `hypothesis`, `confirmed`, or `rejected`, and `location`, `root_cause`, `evidence`, `severity`, `confidence`, `recommendation`.

An unknown `action` fails the task as a parse error. Partial `output` is written on the task row before that.

## Follow-ups

Only the orchestrator creates them, with idempotency key `followup:<parent>:<type>`.

- A confirmed finding, when the mode is not `advisory` and not `manual`, creates `prepare_patch`.
- A successful `prepare_patch` inserts a `patches` row in status `draft` and a `validate_patch` task.
- `unittest` in the worktree, with at least one test and exit code 0, marks the patch `validated`. Otherwise `rejected`. The service directory is not changed.

A hypothesis does not create a patch.

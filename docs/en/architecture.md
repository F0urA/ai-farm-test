# Architecture 0.2.0

This is what is implemented.

## Two processes

One image, two commands.

- `python -m aifarm api` stores desired state and serves REST. It does not run tasks.
- `python -m aifarm worker` on startup marks stuck `claimed`/`running` tasks `interrupted` and reconciles agents from desired state. It then leases and runs work.

Both use one PostgreSQL. Secrets come only from the environment.

## Who decides

The orchestrator does not call a model to decide whether a task may run. It reads flags, task type, dependencies, and finding status.

The operator hands over one task as plain text. The orchestrator stores it as `orchestrate` and, from the model's proposal, creates child tasks of known types and assigns each one to an agent. An empty assignment list creates no tasks. If every proposal is rejected, the parent is `failed` and no worker task exists. If at least one child is queued, the parent is `succeeded` at once: the split is done, and the children are the work. No agent accepts `orchestrate`. The orchestrator then continues the chain itself and does not ask the model again.

Only the orchestrator inserts tasks. An agent returns JSON. A confirmed finding in `auto` mode creates `prepare_patch` when effective autonomy is not `advisory`. In `supervised` mode the task waits for an `approvals` row. A successful patch creates `validate_patch`. That step does not call a model. It runs `python -m unittest discover -s tests -q` in the worktree. The command stored on the service row is not executed.

`manual` creates no follow-ups. `advisory` creates no writes.

## Runtime

`TaskRunner` builds one LangGraph per task: `guard -> act -> guard`. The guard reads the kill switch, `cancel_requested`, and desired state. Pause calls `interrupt`. An HTTP request already sent to a model cannot be cancelled. The call has a timeout.

The model sees the system prompt, a bounded file list from the snapshot or worktree, and the task input. Files are labeled as data, not instructions. The farm history is not copied into the prompt.

## Snapshot and worktree

`fixtures/synthetic_service` is not the git worktree. The worker copies it to `FARM_DATA_DIR/snapshots/<name>`, makes a local commit (git name and email are set only in that repo), and for a patch adds a worktree at `FARM_DATA_DIR/work/<task_id>`. Two agents take the same snapshot under a lock.

Tools: `list_tree`, `read_file`, `search`, `semgrep`, `write_file`. The path is checked before any read or write. Absolute paths and `..` are rejected. There is no shell. `write_file` requires `workspace:write`. Search is a fixed string, via `rg` when present, otherwise a Python scan.

## Data

Tables: `agents`, `agent_config_versions`, `farm_profiles`, `services`, `tasks`, `task_dependencies`, `findings`, `patches`, `artifacts`, `approvals`, `budget_ledger`, `audit_events`, `control_flags`.

Deleting an agent is soft: `deleted_at`, desired `DISABLED`. Task rows stay.

## Profiles

YAML in `src/aifarm/profiles`. Apply changes orchestration mode, global autonomy, and the desired state and limits of existing agents. If there are fewer agents of a type than `count`, the missing ones are cloned disabled and then moved to the profile state. Extras are disabled, not deleted.

## Known debt

- One worker process is supported. A second process beside it was not accepted as a deployment and must not be started.
- A worker restart does not continue a `running` task by itself: output is kept and the status becomes `interrupted`. Resume after an operator pause goes through `PostgresSaver` (`tests/test_v020.py`).
- One token for the whole API.
- A money limit uses known prices only. An unknown price is not treated as zero, and it blocks the next call when a limit is set.
- No UI, no RBAC, and no registry of several independent providers. One `LLM_BASE_URL` is not several providers.

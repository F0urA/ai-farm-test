# Queue

Implemented in `FarmStore.claim_next`.

One transaction locks the agent row with `FOR UPDATE`, then selects a task with `FOR UPDATE OF t SKIP LOCKED`. Two workers do not receive the same row. Lease rules are in `agent-lifecycle.md`.

The lease is `lease_expires_at = now() + lease`. Each `guard` renews it. Other processes' expired `running` tasks become `interrupted` with error `lease_expired`. Tasks this process is still running are left alone.

Worker start marks every `claimed` and `running` task `interrupted` with reason `worker_restart`. Output is kept. The task is not restarted by itself. It can be reassigned.

Cancelling `pending` or `awaiting_approval` sets `cancelled` immediately. Cancelling `running` sets a flag; the runner finishes the step and keeps the `output` already stored.

Reassign is allowed from `pending`, `paused`, `interrupted`, or `failed` onto an agent that accepts the type and is not `DISABLED`.

Idempotency: a repeated `idempotency_key` returns the existing row.

Priority: higher `priority`, then earlier `created_at`.

A dependency blocks leasing until the parent is `succeeded`.

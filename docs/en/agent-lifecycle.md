# Agent lifecycle

Two fields. The operator sets `desired_state`. The worker writes `actual_state`. The model does not change either field.

Desired: `DISABLED`, `IDLE`, `PAUSED`, `DRAINING`.

Actual: `DISABLED`, `STARTING`, `IDLE`, `RUNNING`, `PAUSING`, `PAUSED`, `DRAINING`, `STOPPING`, `ERROR`, `OFFLINE`.

`OFFLINE` is reserved. Worker start does not leave an agent there. It sets the state from desired. Desired `IDLE` becomes `STARTING`, then `IDLE` on the next tick. `DISABLED` stays `DISABLED`.

## Commands

| Command | Meaning |
| --- | --- |
| enable | From `DISABLED`, `ERROR`, or `OFFLINE` to desired `IDLE` and actual `STARTING`. From `DRAINING`, straight to `IDLE`. From `PAUSED`, rejected: use resume. |
| disable | Immediate `DISABLED` when the agent is idle. If `RUNNING` or `PAUSING`: desired `DISABLED`, actual `STOPPING`, and `cancel_requested` on the task. |
| pause | From `RUNNING` to `PAUSING`. The worker reaches `guard`, calls `interrupt`, marks the task `paused` and the agent `PAUSED`. |
| resume | From `PAUSED` to `IDLE`/`IDLE`. The next tick takes the paused task and sends `Command(resume=True)`. |
| graceful_stop | No new tasks. The current one finishes. Actual becomes `DRAINING`. |
| force_stop | Desired stays. The current task is cancelled at the next step boundary. An HTTP call already sent to the model is not aborted. |

After a task the worker calls `settle_after_task`. `STOPPING`, `RUNNING`, and `PAUSING` move to the steady state that matches desired.

A task can be leased only when desired and actual are both `IDLE`, the kill switch is off, service analysis is on, dependencies are `succeeded`, the agent accepts the type, and `assigned_agent_id` is empty or this agent.

A disabled agent gets no tasks and is not enabled by a restart. `test_disabled_agent_survives_restart_and_takes_no_task` covers that.

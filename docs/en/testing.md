# Tests

The command that produced the numbers below:

```text
DATABASE_URL=postgresql://aifarm@127.0.0.1:54329/aifarm
.\.venv\Scripts\python.exe -m pytest --tb=short
```

Date: 2026-12-08. Host: Windows. Python 3.12.10. PostgreSQL 16.15. Last run:

`27 passed, 1 skipped, 1 warning in 11.94s`

Warning: LiteLLM `DeprecationWarning` in `_service_logger.py` (`There is no current event loop`).

Skip: `tests/test_gateway.py::test_live_provider_when_configured`. Pytest reason: `LLM_BASE_URL is not set; live provider was not called`.

## What passed

- State machine with no database: enable, disable, pause, resume, graceful, force, restart does not raise `DISABLED`.
- Policy: an agent cannot loosen `advisory`; a hypothesis and manual mode do not create a patch; supervised mode requires approval.
- Tools: `../` and a write without permission are rejected.
- LangGraph apart from the farm: two graphs reach a barrier together; a SqliteSaver pause resumes in a new process and stdout contains `step=2`.
- Two agents of one type run two tasks at the same time (different threads inside the model call).
- One agent raising leaves the other task `succeeded`.
- The research → patch → unittest chain on a worktree. After the run, `fixtures/synthetic_service/app/records.py` matched its original bytes. The stored patch was `validated`.
- A disabled agent stays disabled after a new `FarmStore` and `recover()`, and takes no task.
- A `model` change is visible on the next call without a new process.
- Cancel at a step keeps `output`; reassign finishes the task on the clone.
- A 10-token limit stops the second call. The ledger has one row.
- The kill switch does not lease the task. `/health` stays 200.
- Cancelling `pending` sets `cancelled`.
- Profile `standby` disables agents.
- LiteLLM calls a local compatible HTTP server and reads usage. That is not a live provider.

## What was not run on Windows

Docker was not installed on the machine where this list was captured.

No live model key was provided.

Later, on Ubuntu `192.168.76.133`, the stack came up, `GET /health` returned `ok`, and pytest in the image reported `27 passed, 1 skipped, 1 warning`. Details are in `README.md`.

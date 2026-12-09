# Changelog

## 0.3.0 — 2026-12-09

A terminal client instead of a web UI.

- `aifarm` opens a prompt_toolkit and Rich REPL. `python -m aifarm api|worker` is unchanged.
- The client uses only REST. Closing it, and Ctrl+C, do not turn on the kill switch and do not stop the worker.
- Slash commands cover agents, tasks, profiles, spend, and local sessions. `/restart`, `/providers`, and `/logs` are explicitly unavailable: the API has no such operations.
- The token is stored in the keyring or in a mode-0600 file, not in shell history.
- `POST /api/v1/consult` explains a farm snapshot and cannot change it. Without `LLM_BASE_URL` the status is 409. There is no stream.
- The worker writes `worker_heartbeat`. `/health` returns the version.
- CLI tests: 10 new ones. The full PostgreSQL 16 suite including them passed. The only skip is still the live provider.

## 0.2.0 — 2026-12-08

The 0.1.0 core stays. States that disagreed with real work are fixed.

- A profile is applied through lifecycle commands. Applying it again does not clone extra agents. `manual` does not enable or disable agents by itself.
- Overlapping commands for one agent go through compare-and-set.
- `max_parallel_tasks` is no longer ignored: a `RUNNING` agent can take another task until the cap. It stays `RUNNING` when another task is still open.
- A paused farm task resumes in a new process through `PostgresSaver`. A worker restart keeps `output` and marks the task `interrupted`, so it is not executed twice.
- An unknown provider price is not stored as zero. `GET /api/v1/usage` returns `cost_micro: null` and the count of those calls. A money limit on an agent stops the next call when a price is missing.
- `GET /api/v1/profiles/{name}/preview` shows the commands before they run.
- `GET /api/v1/control` states the single-worker limit and that a model HTTP call is not aborted mid-flight.
- Service tests do not receive farm secrets. When `bubblewrap` is installed they run with no network and a read-only filesystem outside the worktree. The image installs `bubblewrap`.
- PostgreSQL 16 tests: `38 passed, 1 skipped`. The live provider test is skipped: there is no key.

Not included: a UI, RBAC, Tulip, a separate provider registry, or several worker processes.

## 0.1.0 — 2026-12-08

First core.

- API, worker, PostgreSQL, lifecycle, queue, kill switch, profiles.
- LangGraph as the runtime of one task. LiteLLM as the gateway to an OpenAI-compatible endpoint.
- Executors: code review, a worktree patch, unittest with no model.
- A lab service with one access-check defect. The farm does not rewrite that service directory.
- Tests: 27 passed, 1 skipped. No live provider was called.
- On Ubuntu `192.168.76.133` Compose served the API: `/health` returns `ok`, and the control-plane smoke passed. A task with no `LLM_BASE_URL` fails with an explicit error.
- Startup: schema migration takes an advisory lock, and api and worker use `restart: on-failure`. The Actions Compose job sets its token for the whole job.

Not included: UI, traffic, Redis, Kubernetes, external CLIs, RBAC.

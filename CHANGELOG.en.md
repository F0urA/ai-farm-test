# Changelog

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

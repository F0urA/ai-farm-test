# Changelog

## 0.1.0 — 2026-12-08

First core.

- API, worker, PostgreSQL, lifecycle, queue, kill switch, profiles.
- LangGraph as the runtime of one task. LiteLLM as the gateway to an OpenAI-compatible endpoint.
- Executors: code review, a worktree patch, unittest with no model.
- A lab service with one access-check defect. The farm does not rewrite that service directory.
- Tests: 27 passed, 1 skipped. No live provider was called. Docker Compose was not started.

Not included: UI, traffic, Redis, Kubernetes, external CLIs, RBAC.

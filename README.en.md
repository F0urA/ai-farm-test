# AI Farm

Control plane for several AI agents that review the operator's own lab services. Version 0.1.0.

The farm is not an attack tool. It reads a service tree, prepares a change in a separate git worktree, and runs that service's own tests. It does not rewrite the service directory.

## What works

- REST API and a separate worker process.
- PostgreSQL for agents, the queue, findings, patches, budget, and audit.
- Agent lifecycle with desired and actual state: enable, disable, pause, graceful stop, force stop.
- A queue that uses `FOR UPDATE SKIP LOCKED`, plus cancel, reassign, and recovery when the worker starts.
- One runtime per task: LangGraph. The farm orchestrator is ordinary code, not a model.
- Model gateway: LiteLLM against any OpenAI-compatible endpoint.
- Three executors loaded from configuration: code review, a worktree patch, and `unittest` with no model call.
- Seven profiles. `traffic_monitoring` enables nothing, because traffic agents are not in this version.
- A global kill switch. The API keeps answering.
- Tests against PostgreSQL 16.

## Not in 0.1.0

No UI, Redis, Kubernetes, vector search, Tulip, Suricata, Zeek, SSH, WAF, or external CLIs (Codex, Claude Code, Grok, and others). No multi-user RBAC. Semgrep is not installed in the image: the tool exists and, without the binary, reports that it did not scan. It does not download rules.

Stopping the farm does not stop defended services. They are not in `docker-compose.yml`.

## Run on Linux

Docker Engine, Compose v2, and Git.

```bash
cp .env.example .env
# set FARM_API_TOKEN and, when you have them, LLM_BASE_URL, LLM_API_KEY, LLM_MODEL
docker compose up --build
```

API: `http://<host>:8080`. Header: `Authorization: Bearer <FARM_API_TOKEN>`.

Without a model:

```bash
curl -s http://127.0.0.1:8080/health
```

Then `POST /api/v1/profiles/balanced/apply`, then `POST /api/v1/tasks` with type `research_service` and the `synthetic` service id. The worker picks the task up. With no `LLM_BASE_URL` the model call fails with an explicit error. It does not invent an answer.

Details: [docs/en/deployment.md](docs/en/deployment.md), [docs/en/api.md](docs/en/api.md).

## Tests on a development machine

PostgreSQL 16 and Python 3.12.

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
DATABASE_URL=postgresql://aifarm@127.0.0.1:5432/aifarm .venv/bin/pytest
```

Actual run on 2026-12-08, Windows, Python 3.12.10, PostgreSQL 16.15 on port 54329:

`27 passed, 1 skipped, 1 warning in 11.94s`

Skipped: `test_live_provider_when_configured`, because `LLM_BASE_URL` was unset. The local compatible server in `test_gateway.py` is not a live-provider check. The warning is a LiteLLM `DeprecationWarning` about the event loop.

Docker is not installed on this machine. `docker compose up` was not run here.

## Docs

Russian in `docs/ru/`, English in `docs/en/`. The architecture decision: [docs/decisions/0001-runtime.md](docs/decisions/0001-runtime.md).

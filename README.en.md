# AI Farm

Control plane for several AI agents that review the operator's own lab services. Version 0.6.1.

The farm is not an attack tool. It reads a service tree, prepares a change in a separate git worktree, and runs that service's own tests. It does not rewrite the service directory.

## What works

- REST API and a separate worker process.
- PostgreSQL for agents, the queue, findings, patches, budget, and audit.
- Agent lifecycle with desired and actual state: enable, disable, pause, graceful stop, force stop. Commands compare the stored state so two overlapping commands do not overwrite each other.
- A profile uses those same commands. Standby moves a running agent to `STOPPING` and cancels at the next step. It does not flip the agent to `DISABLED` while the call is still running.
- A queue that uses `FOR UPDATE SKIP LOCKED`, plus cancel, reassign, and recovery when the worker starts. One worker process is the supported deployment.
- One runtime per task: LangGraph. The farm orchestrator is ordinary code, not a model.
- Model gateway: LiteLLM. Dialogue is configured with `/model`. The key stays on the server and is not returned by the API. No live provider was called in this release: there was no key.
- Three executors loaded from configuration: code review, a worktree patch, and `unittest` with no model call.
- Seven profiles. `traffic_monitoring` enables nothing, because traffic agents are not in this version.
- A global kill switch. The API keeps answering.
- Tests against PostgreSQL 16.
- A terminal client, `aifarm`: a REPL, slash commands, and a connection to the API. It does not open the database and it does not stop the worker. See [docs/en/cli.md](docs/en/cli.md).
- A panel on the same port: sign-in, LLM connections, agent cards, text skills, and grants for the five workspace tools.

## Not included

No Redis, Kubernetes, vector search, Tulip, Suricata, Zeek, WAF, external CLIs (Codex, Claude Code, and others), RBAC, or a second worker process. The panel has no tasks or event feed. It does have agents, skills, and the workspace tools. Semgrep is not installed in the image: without the binary it reports that it did not scan. A chat subscription is not an API key.

Stopping the farm does not stop defended services. They are not in `docker-compose.yml`.

## Run on Linux

Docker Engine, Compose v2, and Git.

```bash
cp .env.example .env
# set FARM_API_TOKEN and, when you have them, LLM_BASE_URL, LLM_API_KEY, LLM_MODEL
docker compose up --build
```

Panel: `http://<host>:8080/`. Username `operator`, password `FARM_API_TOKEN`.

API: `http://<host>:8080`. Header: `Authorization: Bearer <FARM_API_TOKEN>`.

Without a model:

```bash
curl -s http://127.0.0.1:8080/health
```

Then `POST /api/v1/profiles/balanced/apply`, then `POST /api/v1/tasks` with type `research_service` and the `synthetic` service id. The worker picks the task up. With no `LLM_BASE_URL` the model call fails with an explicit error. It does not invent an answer.

Details: [docs/en/deployment.md](docs/en/deployment.md), [docs/en/api.md](docs/en/api.md).

## Current state

Repository: [github.com/F0urA/ai-farm](https://github.com/F0urA/ai-farm), branch `main`. The 0.1.0 core is in Git. This is the control plane and three executors on a lab service, not a competition-ready farm.

Verified:

- On Windows, Python 3.12.10 and PostgreSQL 16.15: `27 passed, 1 skipped, 1 warning`. The live provider call was skipped because `LLM_BASE_URL` was unset. The local compatible server in `test_gateway.py` checks the LiteLLM protocol only. The warning is a LiteLLM `DeprecationWarning` about the event loop.
- On Ubuntu 24.04, GitHub Actions job `pytest on Ubuntu` passed the same suite. Run: [actions/runs/48034504205](https://github.com/F0urA/ai-farm/actions/runs/48034504205).
- The image in that run built. The base is `python:3.12-slim` (Debian). Compose PostgreSQL became healthy, and the `api` and `worker` containers reached Started.
- On this Ubuntu host (`192.168.76.133`, Docker 29.9.2, Compose 5.7) `docker compose up --build` brought the stack up. `GET /health` returned `{"status":"ok"}`. The `api` log shows migrate, seed, and uvicorn on `0.0.0.0:8080`. Smoke: `api`, `worker`, and `postgres` running, 401 without a token, the `synthetic` service, seven profiles, and the kill switch leaving `/health` up. Profile `balanced` plus a `research_service` task with no `LLM_BASE_URL` failed with `LLM_BASE_URL is not set`. The SHA-256 of `fixtures/synthetic_service/app/records.py` matched the copy in the image.
- Pytest in that Python 3.12 image against a separate PostgreSQL 16: `27 passed, 1 skipped, 1 warning in 7.44s`. The skip and the warning match the Windows run.

The Postgres image running here is the already present `postgres:16-alpine`, tagged `postgres:16`. The official Debian `postgres:16` layer (119 MB) does not finish downloading: containerd stalls while writing the blob. `docker-compose.yml` still says `postgres:16`.

Not verified:

- A fresh GitHub Actions Compose job. The previous run collected no logs because `FARM_API_TOKEN` was set only on the build step. The workflow now sets the token for the whole job and also runs `docker logs` if Compose cannot start. That file has not been run in Actions yet.
- A run with a real model key.
- Pause and resume of a full task through `PostgresSaver`. Cross-process resume was proven only on a small LangGraph and SqliteSaver.

## Still to test and finish

Startup on this machine is closed. Continue down the same list.

1. Run the updated Compose job in GitHub Actions and confirm `/health` and the smoke checks pass, and that a failure still prints logs.
2. One run with `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL`. `test_live_provider_when_configured` is skipped on purpose. A chat subscription is not an API key.
3. Pause a task at a step boundary and resume it after a new worker process through `PostgresSaver`, not only the SQLite spike.
4. Applying a profile to an agent that is already running does not cancel its current task. Either implement that or keep it as an explicit limit and test it.
5. Money budget. Token limits are enforced. A money cost is stored only when the provider returns one.
6. Semgrep is not in the image and does not download rules. Add it only together with a local rule set.
7. After Compose is stable: traffic agents whose collector stays up when the agent is disabled; RBAC instead of one token; an event stream; a UI. Kubernetes, a second agent framework, a vector store, and the LiteLLM proxy still wait for a separate decision.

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

Docker is not installed on the Windows machine that paragraph describes. The Ubuntu Compose run and pytest are above.

## Docs

Russian in `docs/ru/`, English in `docs/en/`. The architecture decision: [docs/decisions/0001-runtime.md](docs/decisions/0001-runtime.md).

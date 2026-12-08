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

## Current state

Repository: [github.com/F0urA/ai-farm](https://github.com/F0urA/ai-farm), branch `main`. The 0.1.0 core is in Git. This is the control plane and three executors on a lab service, not a competition-ready farm.

Verified:

- On Windows, Python 3.12.10 and PostgreSQL 16.15: `27 passed, 1 skipped, 1 warning`. The live provider call was skipped because `LLM_BASE_URL` was unset. The local compatible server in `test_gateway.py` checks the LiteLLM protocol only. The warning is a LiteLLM `DeprecationWarning` about the event loop.
- On Ubuntu 24.04, GitHub Actions job `pytest on Ubuntu` passed the same suite. Run: [actions/runs/48034504205](https://github.com/F0urA/ai-farm/actions/runs/48034504205).
- The image in that run built. The base is `python:3.12-slim` (Debian). Compose PostgreSQL became healthy, and the `api` and `worker` containers reached Started.

Not verified:

- A live API response. From the GitHub Actions host, `curl http://127.0.0.1:8080/health` first got a connection reset, then connection refused for five minutes. Container logs were not collected: later `docker compose` commands also require `FARM_API_TOKEN`, and that variable was set only on the build step.
- A full start on the lab Ubuntu host `192.168.76.133`. Sources are copied to `~/ai-farm`. Docker 29 and Compose 5.7 are installed. `docker compose up` did not finish, and the farm containers are not running there.
- A run with a real model key.
- Pause and resume of a full task through `PostgresSaver`. Cross-process resume was proven only on a small LangGraph and SqliteSaver.

## Still to test and finish

Close the startup gap before adding features.

1. Make `docker compose up` on Ubuntu serve the API, with `GET /health` returning `ok`. Capture the `api` and `worker` logs and fix whatever leaves port 8080 closed.
2. Fix the GitHub Actions check so `FARM_API_TOKEN` is present for every Compose step. Otherwise a failure has no logs and `docker compose down` fails too. Repeat the smoke test: the `synthetic` service, profiles, 401 without a token, the kill switch, and both processes running.
3. One run with `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL`. `test_live_provider_when_configured` is skipped on purpose. A chat subscription is not an API key.
4. Pause a task at a step boundary and resume it after a new worker process through `PostgresSaver`, not only the SQLite spike.
5. Applying a profile to an agent that is already running does not cancel its current task. Either implement that or keep it as an explicit limit and test it.
6. Money budget. Token limits are enforced. A money cost is stored only when the provider returns one.
7. Semgrep is not in the image and does not download rules. Add it only together with a local rule set.
8. After Compose is stable: traffic agents whose collector stays up when the agent is disabled; RBAC instead of one token; an event stream; a UI. Kubernetes, a second agent framework, a vector store, and the LiteLLM proxy still wait for a separate decision.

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

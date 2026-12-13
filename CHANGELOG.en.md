# Changelog

## 0.6.1 — 2026-12-13

A panel on the same port as the API.

- `GET /` serves sign-in and the LLM connection section. The username is fixed: `operator`. The password is `FARM_API_TOKEN`.
- The screen stores an API key or a Grok device-code sign-in. The secret is not returned. ChatGPT, OpenRouter, and Poe still sign in through `aifarm`, because the callback is `127.0.0.1` only.
- `POST /api/v1/connections/{id}/use` makes a saved connection the dialogue model. Agent cards stay unchanged.

## 0.6.0 — 2026-12-13

Connecting APIs and existing subscriptions.

- The catalog separates an API key, a subscription, and an account. A chat plan is still not an API key.
- ChatGPT keeps the OAuth flow with scope `chatgpt.tokens.use.direct`.
- Grok uses the device-code sign-in at `auth.x.ai` for a Grok or X subscription. That is not an `api.x.ai` key. The token is not returned by the API.
- OpenRouter and Poe browser sign-in issues a key for that account. Poe needs `AIFARM_POE_CLIENT_ID`. The callback is `127.0.0.1` only.
- API-key providers added: Mistral, Groq, Together, Fireworks, Cerebras, Moonshot, NVIDIA, DeepInfra, Hugging Face, Synthetic, NanoGPT, Featherless, Chutes, Ollama Cloud, Inception, and Venice. A known provider's base URL is fixed.
- Secrets are stored in `connection-secrets.json` with mode `0600`. `/providers` lists the catalog and saved connections.

## 0.5.1 — 2026-12-09

The lead model can use a ChatGPT subscription.

- The `chatgpt` provider opens OpenAI's official OAuth flow on `127.0.0.1`. Browser cookies are not read.
- Usage is charged to a Plus or Pro plan only after the user grants `chatgpt.tokens.use.direct`.
- The call uses the public Responses API as a stream, which OpenAI requires. Assignments are still checked before a task is created.
- The token is not printed and is not returned by the API. An OpenAI platform key remains a separate provider. Executors still use `LLM_BASE_URL`.

## 0.5.0 — 2026-12-09

The lead model assigns work to the executors.

- Plain text in `aifarm` goes to `POST /api/v1/lead`.
- The model may create only `research_service`, `prepare_patch`, or `validate_patch`, only on a registered service, and only for an enabled agent that accepts that type.
- An unknown type, a disabled agent, or the kill switch creates no task.
- This reply is not streamed: the server checks the assignments before it answers.

## 0.4.0 — 2026-12-09

Dialogue-model setup without editing code.

- Provider catalog through LiteLLM: OpenAI, Anthropic, Gemini, xAI, DeepSeek, Z.ai, OpenRouter, Ollama, and a custom OpenAI-compatible URL. A chat subscription is not a key.
- `/model` saves the dialogue model. The key is not returned by the API and is not written to history. Agent models stay as they are.
- `/consult` sends the last 8 turns and a farm snapshot. It is told not to invent missing facts. On request it returns SSE with no artificial delay.
- Dialogue spend is separate from tasks (`source=dialogue`). An unknown price is not shown as zero.
- `/session clear` deletes local messages after confirmation.
- If `bubblewrap` cannot create a namespace, patch validation runs as a process with farm secrets removed and says so in the report.
- No live provider was called: there is no key. Full pytest: 53 passed, 1 skipped.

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

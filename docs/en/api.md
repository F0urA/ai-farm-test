# HTTP API

Prefix `/api/v1`. Except for `/health` and `POST /api/v1/session`, send `Authorization: Bearer <FARM_API_TOKEN>`.

The panel is `GET /`. The username is fixed: `operator`. The password is that same token. After sign-in the panel keeps it in the tab.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | Panel: sign-in and LLM connections. |
| GET | `/health` | `{"status":"ok","version":"..."}`, no token. Database failure returns 503. |
| POST | `/api/v1/session` | Panel sign-in. `{"username":"operator","password":"<token>"}`. The password is not written to the audit. |
| GET | `/metrics` | Prometheus. |
| GET, POST | `/api/v1/agents` | List and create. A new agent is `DISABLED`. |
| GET, PATCH, DELETE | `/api/v1/agents/{id}` | Read, change model and limits, soft-delete. |
| POST | `/api/v1/agents/{id}/clone` | Copy, left `DISABLED`. |
| POST | `/api/v1/agents/{id}/commands` | `{"command":"enable\|disable\|pause\|resume\|graceful_stop\|force_stop"}`. |
| GET, POST | `/api/v1/tasks` | List and create. |
| GET | `/api/v1/tasks/{id}` | One task, including `output`. |
| POST | `/api/v1/tasks/{id}/cancel` | Cancel. |
| POST | `/api/v1/tasks/{id}/reassign` | `{"agent_id":"..."}`. |
| GET, POST | `/api/v1/services` | Registry. `root_path` must sit under an allowed root. |
| POST | `/api/v1/services/{id}/analysis` | `{"enabled":true\|false}`. |
| GET | `/api/v1/profiles` | Profiles stored in the database. |
| GET | `/api/v1/profiles/{name}/preview` | Commands the profile would run. Changes nothing. |
| POST | `/api/v1/profiles/{name}/apply` | Apply through the lifecycle. A second call is idempotent. |
| GET | `/api/v1/usage` | Tokens and cost by farm, agent, model, and task. `cost_micro` is null when a price is unknown. |
| GET | `/api/v1/models` | Provider catalog and the dialogue settings, without the key. |
| GET | `/api/v1/connections` | Catalog and saved connections, without secrets. |
| POST | `/api/v1/connections` | Save a key or a completed sign-in. `api_key` is write-only. |
| DELETE | `/api/v1/connections/{id}` | Remove a connection and its secret. |
| POST | `/api/v1/connections/{id}/use` | Make a saved connection the dialogue model. The secret is not returned. |
| POST | `/api/v1/connections/sign-in` | Start, poll, exchange, and finish sign-in. The token is not in the response. |
| GET | `/api/v1/connections/{id}/models` | List models with the saved secret. |
| PUT | `/api/v1/models/dialogue` | Save the dialogue model. `api_key` is write-only. |
| POST | `/api/v1/models/check` | One short live "pong" call. |
| POST | `/api/v1/consult` | Explain a farm snapshot. It cannot change agents or tasks. 409 when no model is configured. `stream: true` returns SSE. |
| GET | `/api/v1/findings` | Findings. |
| GET | `/api/v1/patches` | Patches and the validation verdict. |
| GET | `/api/v1/approvals` | Pending and decided. |
| POST | `/api/v1/approvals/{id}` | `{"decision":"approve\|reject"}`. |
| GET | `/api/v1/audit` | Recent events. |
| GET | `/api/v1/control` | Kill switch, autonomy, mode, and explicit limits (one worker, a model HTTP call is not aborted). |
| POST | `/api/v1/control/kill` | Turn the kill switch on. |
| POST | `/api/v1/control/resume` | Turn it off. Disabled agents stay disabled. |

Errors are `{"detail":"..."}`. 401 token, 403 policy, 404 missing row, 409 illegal transition.

Creating an agent does not accept `desired_state`. State changes only through a command.

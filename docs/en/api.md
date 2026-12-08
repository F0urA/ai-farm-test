# HTTP API

Prefix `/api/v1`. Except for `/health`, send `Authorization: Bearer <FARM_API_TOKEN>`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | `{"status":"ok"}`, no token. Database failure returns 503. |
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
| POST | `/api/v1/profiles/{name}/apply` | Apply without a restart. |
| GET | `/api/v1/findings` | Findings. |
| GET | `/api/v1/patches` | Patches and the validation verdict. |
| GET | `/api/v1/approvals` | Pending and decided. |
| POST | `/api/v1/approvals/{id}` | `{"decision":"approve\|reject"}`. |
| GET | `/api/v1/audit` | Recent events. |
| GET | `/api/v1/control` | Kill switch, autonomy, mode. |
| POST | `/api/v1/control/kill` | Turn the kill switch on. |
| POST | `/api/v1/control/resume` | Turn it off. Disabled agents stay disabled. |

Errors are `{"detail":"..."}`. 401 token, 403 policy, 404 missing row, 409 illegal transition.

Creating an agent does not accept `desired_state`. State changes only through a command.

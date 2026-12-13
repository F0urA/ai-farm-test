# CLI commands

The registry is `src/aifarm/cli/registry.py`. An unavailable command prints why and changes nothing.

| Command | State | What it does |
| --- | --- | --- |
| /help | yes | Lists commands and whether each one is available |
| /status /doctor /version | yes | `/health`, `/api/v1/control`, worker heartbeat |
| /clear /refresh /settings /config | yes | Screen, name cache, local settings with the token hidden |
| /exit | yes | Leaves the client |
| /agents /agent | yes | Table and prompt context. Context does not start a task |
| /enable /disable /pause /resume | yes | `POST /agents/{id}/commands`. The server body is what is shown |
| /clone /delete | yes | The clone stays disabled. Delete asks first |
| /create | yes | Wizard. The new agent is disabled |
| /restart | no | The API has no restart command |
| /tasks /task /queue /cancel /results | yes | Queue, one task, cancel |
| /history /events | yes | Audit. `/events` shows rows newer than the previous call |
| /models /model | yes | `/model` is the dialogue-provider wizard. `/model agent` changes one card. The key is not printed |
| /providers | yes | API and subscription catalog, plus saved connections. `remove` deletes the secret |
| /budget /usage | yes | `GET /api/v1/usage`. An unknown price is not shown as zero |
| /services /profiles | yes | Lists |
| /profile | yes | Preview first. Apply only after confirmation |
| /logs | no | The API does not serve process logs. Use /history |
| /approvals | yes | Approval rows |
| /stop | yes | Kill switch after you type `stop` |
| /new /sessions /session /rename /export | yes | Local dialogue sessions, not LangGraph checkpoints |

Examples:

```text
/agents
/enable security-research
/tasks pending
/profile standby
/usage
```

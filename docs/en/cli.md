# Terminal client

`aifarm` talks to an API that is already running. It does not open PostgreSQL, and closing it does not stop the worker.

## Install

From the repository, Python 3.12:

```bash
python -m venv .venv
.venv/bin/pip install -e .
.venv/bin/aifarm --help
.venv/bin/aifarm --version
```

The server is still:

```bash
python -m aifarm api
python -m aifarm worker
```

or `docker compose up --build`.

## First connection

In a terminal:

```bash
aifarm connect
```

The wizard asks for the URL, the token (hidden, not written to history), a connection name, language, theme, and an optional dialogue model. It then runs the same checks as `/doctor`.

Without a terminal:

```bash
aifarm connect lab --url http://127.0.0.1:8080 --token "$FARM_API_TOKEN"
```

The token goes to the system keyring when the `keyring` module works. Otherwise it is stored in `~/.config/aifarm/credentials.json` with mode `0600`. Later launches do not ask again.

`AIFARM_URL` and `AIFARM_TOKEN` override the saved connection. Several names can be stored; `aifarm connect lab` makes that name active.

Override the directory with `AIFARM_CONFIG_DIR`.

## Run

```bash
aifarm
aifarm chat
aifarm chat --resume SESSION_ID
aifarm status
aifarm agents list
aifarm tasks list
aifarm profiles list
aifarm doctor
aifarm config
aifarm monitor
```

`aifarm` opens the REPL. `aifarm monitor` redraws tables every three seconds. Ctrl+C in either place does not turn on the kill switch.

The pictures below are captures of this client against the real API (the agent was enabled with `/enable`, the task was created through the API, and the worker had just written a heartbeat). The PNG is the text Rich printed, without color.

![Startup](../images/cli-start.png)

![Agents and tasks](../images/cli-agents.png)

## Keys

- Enter sends the line.
- Alt+Enter inserts a newline.
- Tab completes commands and names from the last cache. Tab does not call the network.
- Up, Down, and Ctrl+R walk `~/.config/aifarm/history`.
- Ctrl+C cancels the current input.
- Ctrl+D closes the client.
- A farm-wide stop is only `/stop`, and only after you type the word `stop`.

## Dialogue

Text that does not start with `/` is sent to `POST /api/v1/consult`. The server returns one complete message. There is no stream, and the client does not pretend there is one. If no model is configured, the result is an error, not a made-up answer. The reply is not executed as a command.

## Limits

- The server has one `LLM_BASE_URL`. There is no provider registry: `/providers` says so.
- `/restart` and `/logs` are unavailable because the API has no such operations.
- There is no SSE. `/events` reads audit rows that were stored.
- Until RBAC exists, do not publish the API on the public internet.
- `aifarm monitor` does not use Textual.

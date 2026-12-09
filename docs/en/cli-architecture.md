# CLI architecture

Decision: [docs/decisions/0003-cli.md](../decisions/0003-cli.md).

```text
src/aifarm/cli/
  main.py        aifarm entry and commands outside the REPL
  repl.py        session, dialogue, confirmations
  screen.py      full screen: card, input, status, repaint on resize
  handlers.py    slash-command handlers
  registry.py    the single registry
  client.py      HTTPX, no database
  config.py      connections and the secret
  sessions.py    local dialogue history
  render.py      startup screen and tables
  sanitize.py    strip ANSI/OSC and mask secrets
```

Input is never sent to a shell. A model reply is not parsed as a command. Untrusted API text goes through `plain()` before it is printed.

Completion reads a cache updated by `/refresh` and by successful commands. Tab does not wait on the network.

Several clients read one API. Farm state lives on the server.

Diagnosis: `aifarm doctor` and `/doctor`. They report an unreachable API, a rejected token, a major version mismatch, a missing heartbeat, and a dialogue model that is not configured, as separate lines.

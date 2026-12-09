# Security 0.2.0

## Implemented

- Secrets are not in Git. `.env.example` is empty. The API token is compared with `secrets.compare_digest`. An empty token refuses to start.
- The model key is passed only to LiteLLM. It is not logged.
- Tools get no shell. Arguments are not concatenated into a command line.
- Reads and writes stay inside the snapshot or the worktree. Leaving the directory is denied.
- The validator runs a fixed argv: the current interpreter and `unittest discover`. The command stored on the service row is ignored. `DATABASE_URL`, `FARM_API_TOKEN`, and the `LLM_*` variables are removed from the environment first. When `bubblewrap` is installed the process also has no network, and files outside the worktree are read-only. A worktree by itself is not a sandbox.
- A service registered through the API must sit under `fixture_dir` or `data_dir`.
- File contents are passed to the model as data. The prompt says not to follow instructions found in files.
- Effective autonomy is the stricter of the farm mode and the agent mode. An agent cannot loosen farm policy.
- `advisory` does not write.
- An unvalidated diff is not copied onto the service directory. The API has no such method.
- The kill switch is a database flag. The worker stops leasing. Running tasks see cancel at the next `guard`. The API stays up.
- The token budget is checked before the call. The optional farm cap is the `farm_token_limit` flag.
- A disabled agent is not enabled by itself when the worker restarts.
- Deleting an agent does not delete its tasks.

## Not done

No RBAC, no per-user identities, no container network policy beyond Compose, no artifact signing, no scrubbing of arbitrary secrets inside a service tree. If a repository contains a key, the model can read it. Do not put production keys there.

Force stop does not abort an HTTP request that has already been sent to the model API.

## The lab defect

In `fixtures/synthetic_service/app/records.py`, `can_read` returns true without comparing the owner. That is a local access-check mistake in the fixture. The service test expects `PermissionError` for another user. The farm must fix a copy, not this file.

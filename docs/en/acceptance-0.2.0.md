# Acceptance 0.2.0

Date: 2026-12-08. Branch `v0.2.0-core`. No live model key was provided.

Pytest environment: the `python:3.12` image that already holds the `ai-farm-api` dependencies, source mounted from the host (`PYTHONPATH=/src/src`), and a separate PostgreSQL 16. Command:

```text
python -m pytest --tb=short
```

Result: `38 passed, 1 skipped, 1 warning in 9.99s`. The skip is `test_live_provider_when_configured` because `LLM_BASE_URL` is unset. The warning is a LiteLLM `DeprecationWarning`.

The image that installs `bubblewrap` built in the Compose job (`48144618371`). No test asserted that a unittest report starts with `sandbox=bubblewrap`. The 0.1.0 stack on this host was already answering `GET /health` before this stage.

| Requirement | Command / test | Result | Status |
| --- | --- | --- | --- |
| Compose serves the API and the worker | GitHub Actions `48144618371`, job Compose on Ubuntu | success, including `/health` and profile smoke | PASS |
| API and worker are independent | Same stack: the API answers while the worker runs a task | True in 0.1.0 and still true in the 0.2.0 code | PASS |
| Several instances of one type | `test_two_workers_cannot_claim_one_task` clones research | The clone is created and enabled | PASS |
| Independent tasks in parallel | `test_two_agents_run_at_the_same_time`, `test_parallel_cap_claims_two_tasks_for_one_agent` | Two agents, and two slots of one agent, both finish | PASS |
| Disabling one agent does not stop the others | `test_one_agent_failure_does_not_stop_the_other` | The other task is `succeeded` | PASS |
| A disabled agent takes no new task | `test_disabled_agent_survives_restart_and_takes_no_task` | The task stays `pending` | PASS |
| Profile change during a task | `test_standby_during_a_call_does_not_mark_the_agent_disabled` | Desired `DISABLED`, cancel at the step boundary, one model call | PASS |
| Pause and resume through PostgreSQL | `test_farm_task_pauses_and_resumes_from_postgres` | The new process sees `Tool result`, status `succeeded`, `calls=1` | PASS |
| Restart keeps the result and does not run the task twice | `test_restart_keeps_partial_output_and_does_not_run_the_task_again` | `output.note` kept, status `interrupted`, no second run | PASS |
| Disabled stays disabled | `test_disable_is_sticky_across_restart` and the restart test above | `DISABLED` after `recover` | PASS |
| No double claim | `test_two_workers_cannot_claim_one_task` | Exactly one `claim_next` won | PASS |
| Budget under parallel work | `test_token_limit_stops_a_second_call`, `test_unknown_cost_is_not_reported_as_zero` | The second call stops; an unknown price is not zero | PASS |
| Workspace isolation | `test_pipeline_keeps_the_service_tree_and_validates_the_worktree`, `test_symlink_outside_the_workspace_is_rejected`, `test_unittest_environment_drops_farm_secrets` | The fixture file is unchanged, an escaping symlink is rejected, secrets are not in the test environment | PASS. The bubblewrap kernel path was not run in this pass |
| The source service is not rewritten | The same pipeline test | `records.py` bytes matched | PASS |
| Kill switch | `test_kill_switch_blocks_claims_and_api_stays_up` | The new task is not claimed, `/health` is 200 | PASS |
| Tests are reproducible | Full pytest, above | 38 passed, 1 skipped | PASS |
| Docs match the code | README, API, and ADR 0002 checked against `manager.py`, `store.py`, `sandbox.py` | The 0.1.0 profile and cost mismatches are corrected in those files | PASS |
| A real LLM | No key | No call was made | NOT TESTED |
| Web UI | Out of P0 | None | NOT TESTED |
| Traffic source | Out of P0 | No adapter | NOT TESTED |
| GitHub Actions on the 0.2.0 commit | https://github.com/F0urA/ai-farm/actions/runs/48144618371 | pytest and Compose success at `6e3c002` | PASS |

## Limits

- One worker process.
- A model request that has already been sent runs until its timeout.
- `bubblewrap` is in the Dockerfile and was not exercised on a built 0.2.0 image.
- One `LLM_BASE_URL` is not a registry of independent providers.

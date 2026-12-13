# Next

0.4.0, on branch `v0.4.0-models`, adds the provider catalog and `/model`. It is not merged to `main` yet. A live provider call was not made: there is no key. Next is that call once a key exists, then RBAC if more than one operator uses the farm.

1. Re-run the GitHub Actions Compose job with the token set for the whole job.
2. One live run with `LLM_BASE_URL`, as a test that is not skipped.
3. Pause and resume of a full farm task through `PostgresSaver`, not only the SQLite spike.
4. Local Semgrep rules with no network fetch. Put the binary in the image when a rule set exists.
5. Traffic agents. Collection (Tulip or another tool) stays a process outside the agent: disabling the agent does not stop it.
6. Correlation and defensive rules only after an operator approval.
7. RBAC instead of one token.
8. An event stream over WebSocket or SSE.
9. The rest of the UI after the API stops changing every week. Sign-in and LLM connections are already served at `GET /`.
10. Review-quality evaluation on Cybench or NYU CTF Bench, as a separate loop, not a core dependency.

Not planned without a separate decision: Kubernetes, a second agent framework, a vector database, the LiteLLM proxy, embedding PentestGPT or Buttercup.

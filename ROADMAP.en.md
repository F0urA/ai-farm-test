# Next

0.2.0 keeps the lifecycle and profiles aligned with the work an agent is actually doing, resumes a paused farm task through `PostgresSaver`, and does not present an unknown price as zero. On Ubuntu `192.168.76.133` the 0.1.0 stack came up; the 0.2.0 image with `bubblewrap` was not rebuilt in this run.

1. Re-run the GitHub Actions Compose job with the token set for the whole job.
2. One live run with `LLM_BASE_URL`, as a test that is not skipped.
3. Pause and resume of a full farm task through `PostgresSaver`, not only the SQLite spike.
4. Local Semgrep rules with no network fetch. Put the binary in the image when a rule set exists.
5. Traffic agents. Collection (Tulip or another tool) stays a process outside the agent: disabling the agent does not stop it.
6. Correlation and defensive rules only after an operator approval.
7. RBAC instead of one token.
8. An event stream over WebSocket or SSE.
9. A UI after the API stops changing every week.
10. Review-quality evaluation on Cybench or NYU CTF Bench, as a separate loop, not a core dependency.

Not planned without a separate decision: Kubernetes, a second agent framework, a vector database, the LiteLLM proxy, embedding PentestGPT or Buttercup.

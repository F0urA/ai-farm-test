# Existing solutions

Snapshot 2026-12-08. "Read" means the page was opened in this session. "From a survey" means a secondary article, not that project's README. No code from these repositories was copied into the farm.

## Read directly

**LangGraph** — https://github.com/langchain-ai/langgraph  
README as of 2026-12-08: MIT, low-level runtime, durable execution, human-in-the-loop, memory. Postgres checkpoints are described in the docs and in a November 2026 interrupt write-up: `PostgresSaver` / `AsyncPostgresSaver`, package `langgraph-checkpoint-postgres`. Installed version: 1.2.25. Used as the runtime of a single task.

**Buttercup** — https://github.com/trailofbits/buttercup  
README: a CRS for DARPA AIxCC. Components: orchestrator, seed generator, an OSS-Fuzz fuzzer, program model, patcher. The tree contains `litellm`, `redis`, and `deployment`. README requirements: 8 CPU, 16 GB, 100 GB, Linux x86_64, C/Java targets with an OSS-Fuzz harness. `make deploy` brings up pods, so Kubernetes. That is a different product from a Compose farm. The only idea taken is the shape: a finding with evidence, a separate patch check, an LLM budget. The LICENSE text was not opened in this session. Read it before copying any file.

**LiteLLM** — https://pypi.org/project/litellm/  
PyPI showed 1.112.3 on 2026-12-07. The page describes a library and a proxy that speak one OpenAI format to many providers. We use the library. We do not run the proxy: provider keys should not live in a second service. Write-ups of CVE-2026-145672 say the issue is the enterprise proxy before the October 2026 patch releases; the advisory excludes open-source installs without an enterprise license. We still do not run the proxy.

## From surveys, not from those READMEs

Sources: a framework comparison dated 7 November 2026 (masaischool), Drydock on 5 October 2026, agentscamp (updated 27 November 2026), Armur and orcarouter on CAI (November–December 2026), a DEV Community note on 2 December 2026 about pentest tools.

- **AutoGen.** Surveys say Microsoft archived the repository, last release about 0.7.5 (30 September 2025), and points new users at Microsoft Agent Framework. Not a dependency.
- **Microsoft Agent Framework.** Surveys: MIT, 1.0 on 3 April 2026, graphs, checkpoints, approvals, Python and .NET. A recorded alternative, not a dependency. See ADR 0001.
- **CrewAI.** Surveys: MIT, active, roles and Flows. Too high-level for the queue and budgets.
- **OpenAI Agents SDK.** Surveys: MIT, a small loop, handoffs, guardrails. The loop stays inside the SDK. Agent Manager has to own the loop.
- **PydanticAI.** Surveys: MIT, a typed loop, durability through Temporal, DBOS, Prefect, or Restate. Temporal is not in this version. Pydantic as the schema library is.
- **CAI** (aliasrobotics/cai). Surveys: repository archived on 28 August 2026, mixed license (MIT plus proprietary research-only parts). Not installed.
- **PentestGPT.** Surveys: MIT, active, pentest and CTF modes. A different product, with an offensive loop. Not embedded.

Cybench and NYU CTF Bench are not wired in. They are a later way to score review quality, not a core dependency.

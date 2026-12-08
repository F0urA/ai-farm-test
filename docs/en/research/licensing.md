# Licensing

No code from other projects was copied. Below is what was checked, and what this note will not claim.

## Checked on the project page

- LangGraph, GitHub README, 2026-12-08: MIT badge. Installed from PyPI as a dependency.

## Installed from PyPI; LICENSE text was not opened in this session

FastAPI, Pydantic, psycopg, PyYAML, httpx, prometheus-client, the LangGraph checkpoint packages, LiteLLM, pytest. Before an organization ships this, compare each LICENSE in the installed distribution. Versions are in `requirements.lock`.

LiteLLM is used as a library. The proxy that CVE-2026-145672 write-ups describe is not run.

## Not dependencies

Buttercup, CAI, PentestGPT, AutoGen, CrewAI, OpenAI Agents SDK, PydanticAI, Microsoft Agent Framework. Buttercup has a LICENSE file in the repository; this note does not quote it, because it was not opened. Surveys describe CAI as mixed-license and archived. That is enough not to install the package, and not enough to restate the terms.

## Ours

Code under `src/aifarm` and the fixture were written for this repository. A LICENSE file for the farm itself is not chosen yet. That is the repository owners' decision, not a technical one.

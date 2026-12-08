# Framework comparison

The farm needs a framework for a pause at a step boundary, a checkpoint, and resume. It does not need the framework to assign agents or spend the budget.

| Option | What it gives | Why it is in, or out |
| --- | --- | --- |
| LangGraph 1.2.25 | Graph, interrupt, SQLite and Postgres checkpoints, MIT on the README | Chosen as the runtime of one task. The 2026-12-08 spike passed. |
| A hand-written loop | Full control | Fallback if LangGraph stops fitting. No reason to duplicate it while the spike passes. |
| Microsoft Agent Framework | Graphs and approvals, MIT according to surveys | Younger in this sample and a second orchestration style. Not included. |
| OpenAI Agents SDK | A short loop | Session and loop stay inside the SDK. |
| CrewAI | Roles | Hides the queue and the limits. |
| PydanticAI | Types and tools | Long runs go through Temporal or similar. An extra system. |
| AutoGen | — | Surveys call it archived. |

The orchestrator, Agent Manager, queue, policy, and tool gateway are written here. They are not handed to the framework.

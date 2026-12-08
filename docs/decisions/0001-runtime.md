# ADR 0001: LangGraph executes one task, the farm owns the fleet

Status: accepted (2026-12-08)

## Russian

LangGraph не управляет фермой. Он исполняет одну уже выданную задачу: checkpoint, пауза через `interrupt`, возобновление по `thread_id`. Жизненный цикл экземпляра, очередь, бюджет, разрешения и kill switch написаны обычным кодом и проверяются тестами без модели. Второй агентный фреймворк не подключаем. Если runtime придётся сменить, меняется адаптер, не таблицы.

Проверка 2026-12-08: `tests/test_langgraph_spike.py` прошёл. Два графа пересеклись на барьере. Пауза в SqliteSaver продолжилась в новом процессе (`step=2`).

## Context

The farm needs a durable per-task loop and a control plane that still works when the model is wrong or silent. Critical decisions (who may run, what a tool may touch, when to stop spending) must not be delegated to the model.

## Decision

- Use LangGraph 1.2.25 as the only agent framework, inside `TaskRunner`.
- Persist farm state in PostgreSQL. The worker uses `PostgresSaver` for graph checkpoints. Tests of the farm loop use `MemorySaver`. The spike uses `SqliteSaver` so a second process can resume.
- Call models through LiteLLM with the `openai/` prefix and a configurable `api_base`.
- Do not adopt AutoGen, CrewAI, the OpenAI Agents SDK, PydanticAI, or Microsoft Agent Framework in this version.
- Do not vendor PentestGPT, CAI, or Buttercup.

## Consequences

- Pause and resume depend on LangGraph interrupts and a checkpointer.
- An HTTP call already sent to a model cannot be cancelled. Force stop takes effect at the next step boundary, after the request returns or hits its timeout.
- A future runtime must implement the same `run(..., resume=)` result: succeeded, paused, interrupted, or failed.

## Alternatives

Microsoft Agent Framework (reported MIT, 1.0 in April 2026) has graphs, checkpoints, and approvals. It is younger here and would be a second orchestration style. It stays a recorded alternative, not a dependency. A hand-written loop remains the fallback if LangGraph stops fitting; that change would be ADR 0002.

# Протокол задачи

Обмен структурированный. Свободный текст модели сам по себе командой не является: исполнитель ищет один JSON-объект с полем `action`.

## Задача

`id`, `parent_id`, `service_id`, `task_type`, `priority`, `status`, `assigned_agent_id`, `required_capabilities`, `input`, `output`, `evidence`, `confidence`, `prompt_tokens`, `completion_tokens`, `cost_micro`, `cancel_requested`, `idempotency_key`, `lease_expires_at`, `error`, `created_at`, `started_at`, `finished_at`.

Статусы: `pending`, `awaiting_approval`, `claimed` (в схеме есть, выдача сразу ставит `running`), `running`, `paused`, `succeeded`, `failed`, `cancelled`, `interrupted`.

## Действия модели

- `{"action":"tool","name":"read_file","arguments":{"path":"app/records.py"}}` — имя должно быть в списке инструментов агента.
- `{"action":"write_file","path":"app/records.py","content":"..."}` — только при праве `workspace:write` и автономности не `advisory`.
- `{"action":"final","finding":{...}}` — находка со статусом `hypothesis`, `confirmed` или `rejected`, полями `location`, `root_cause`, `evidence`, `severity`, `confidence`, `recommendation`.

Неизвестный `action` завершает задачу ошибкой разбора. Частичный `output` пишется в строку задачи до этого.

## Продолжения

Их создаёт оркестратор, с ключом идемпотентности `followup:<parent>:<type>`.

- Подтверждённая находка и режим не `advisory` и не `manual` → `prepare_patch`.
- Успешный `prepare_patch` → строка `patches` со статусом `draft` и задача `validate_patch`.
- `unittest` в worktree с хотя бы одним тестом и кодом 0 → патч `validated`. Иначе `rejected`. Каталог сервиса не меняется.

Гипотеза патч не порождает.

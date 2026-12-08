# Приёмка 0.2.0

Дата: 2026-12-08. Ветка `v0.2.0-core`. Живой ключ модели не передавался.

Окружение pytest: контейнер `python:3.12` с зависимостями образа `ai-farm-api`, код смонтирован с хоста (`PYTHONPATH=/src/src`), отдельный PostgreSQL 16. Команда:

```text
python -m pytest --tb=short
```

Результат: `38 passed, 1 skipped, 1 warning in 9.99s`. Пропуск — `test_live_provider_when_configured`, переменной `LLM_BASE_URL` нет. Предупреждение — `DeprecationWarning` внутри LiteLLM.

Образ с `bubblewrap` собрался в job Compose (`48144618371`). Отдельного теста, что отчёт unittest начинается с `sandbox=bubblewrap`, не было. На хосте стек 0.1.0 к началу этапа уже отвечал на `GET /health`.

| Требование | Команда / тест | Результат | Статус |
| --- | --- | --- | --- |
| Compose поднимает API и worker | GitHub Actions `48144618371`, job Compose on Ubuntu | success, smoke `/health` и профили | PASS |
| API и worker независимы | Тот же стек: API отвечает, пока worker исполняет задачу | Так устроено и в 0.1.0, и в коде 0.2.0 | PASS |
| Несколько экземпляров одного типа | `test_two_workers_cannot_claim_one_task` клонирует research | Клон создаётся и включается | PASS |
| Параллельные независимые задачи | `test_two_agents_run_at_the_same_time`, `test_parallel_cap_claims_two_tasks_for_one_agent` | Два агента и два слота одного агента доходят до конца | PASS |
| Отключение одного не останавливает остальных | `test_one_agent_failure_does_not_stop_the_other` | Вторая задача `succeeded` | PASS |
| Выключенный агент не берёт задачи | `test_disabled_agent_survives_restart_and_takes_no_task` | Задача остаётся `pending` | PASS |
| Профиль во время задачи | `test_standby_during_a_call_does_not_mark_the_agent_disabled` | Желаемое `DISABLED`, отмена на границе шага, один вызов модели | PASS |
| Пауза и продолжение через PostgreSQL | `test_farm_task_pauses_and_resumes_from_postgres` | Новый процесс видит `Tool result`, статус `succeeded`, `calls=1` | PASS |
| Рестарт не теряет результат и не выполняет задачу дважды | `test_restart_keeps_partial_output_and_does_not_run_the_task_again` | `output.note` сохранён, статус `interrupted`, повторного запуска нет | PASS |
| Выключенный остаётся выключенным | `test_disable_is_sticky_across_restart` и тест restart выше | `DISABLED` после `recover` | PASS |
| Нет двойного назначения | `test_two_workers_cannot_claim_one_task` | Ровно один `claim_next` получил задачу | PASS |
| Бюджет при параллельной работе | `test_token_limit_stops_a_second_call`, `test_unknown_cost_is_not_reported_as_zero` | Второй вызов обрывается; неизвестная цена не равна нулю | PASS |
| Изоляция рабочих копий | `test_pipeline_keeps_the_service_tree_and_validates_the_worktree`, `test_symlink_outside_the_workspace_is_rejected`, `test_unittest_environment_drops_farm_secrets` | Файл фикстуры не меняется, symlink наружу отвергнут, секреты не попадают в env теста | PASS. Ядро `bubblewrap` в этом прогоне не проверялось |
| Исходный сервис не переписывается | Тот же pipeline-тест | Байты `records.py` совпали | PASS |
| Kill switch | `test_kill_switch_blocks_claims_and_api_stays_up` | Новая задача не берётся, `/health` = 200 | PASS |
| Тесты воспроизводимы | Полный pytest, см. выше | 38 passed, 1 skipped | PASS |
| Документация совпадает с кодом | Сверка README, API и ADR 0002 с `manager.py`, `store.py`, `sandbox.py` | Расхождения 0.1.0 про профиль и цену исправлены в этих файлах | PASS |
| Настоящий LLM | Ключ не задан | Вызов не делался | NOT TESTED |
| Веб-интерфейс | Не входил в P0 | Нет | NOT TESTED |
| Источник трафика | Не входил в P0 | Нет адаптера | NOT TESTED |
| GitHub Actions на коммите 0.2.0 | https://github.com/F0urA/ai-farm/actions/runs/48144618371 | pytest и Compose success на `6e3c002` | PASS |

## Ограничения

- Один процесс worker.
- Запрос к модели, который уже ушёл, завершается по тайм-ауту.
- `bubblewrap` заявлен в Dockerfile и не прогнан на собранном образе 0.2.0.
- Один `LLM_BASE_URL` не является реестром независимых провайдеров.

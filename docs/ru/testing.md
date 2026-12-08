# Тесты

Команда, которая дала цифры ниже:

```text
DATABASE_URL=postgresql://aifarm@127.0.0.1:54329/aifarm
.\.venv\Scripts\python.exe -m pytest --tb=short
```

Дата: 2026-12-08. Хост: Windows. Python 3.12.10. PostgreSQL 16.15. Итог последнего прогона:

`27 passed, 1 skipped, 1 warning in 11.94s`

Предупреждение: LiteLLM `DeprecationWarning` в `_service_logger.py` (`There is no current event loop`).

Пропуск: `tests/test_gateway.py::test_live_provider_when_configured`. Причины в выводе pytest: `LLM_BASE_URL is not set; live provider was not called`.

## Что именно зелёное

- Машина состояний без базы: enable, disable, pause, resume, graceful, force, рестарт не поднимает `DISABLED`.
- Политика: агент не ослабляет `advisory`; гипотеза и ручной режим не создают патч; supervised требует одобрения.
- Инструменты: путь `../` и запись без права отвергаются.
- LangGraph отдельно от фермы: два графа одновременно доходят до барьера; пауза в SqliteSaver продолжается новым процессом, в stdout есть `step=2`.
- Два агента одного типа исполняют две задачи параллельно (разные потоки внутри вызова модели).
- Падение одного агента оставляет вторую задачу `succeeded`.
- Цепочка research → patch → unittest на worktree. Файл `fixtures/synthetic_service/app/records.py` после прогона совпал с исходными байтами. Патч в базе `validated`.
- Выключенный агент после нового `FarmStore` и `recover()` остаётся выключенным и не берёт задачу.
- Смена `model` видна следующему вызову без нового процесса.
- Отмена на шаге сохраняет `output`, переназначение доводит задачу на клоне.
- Лимит 10 токенов обрывает второй вызов, в журнале одна запись.
- Kill switch не отдаёт задачу, `/health` остаётся 200.
- Отмена `pending` ставит `cancelled`.
- Профиль `standby` выключает агентов.
- LiteLLM ходит в локальный совместимый HTTP и читает usage. Это не живой провайдер.

## Что не запускалось на Windows

На машине, где снят этот список, Docker не был установлен.

Живой ключ модели не передавался.

Позже на Ubuntu `192.168.76.133` стек поднялся, `GET /health` вернул `ok`, pytest в образе дал `27 passed, 1 skipped, 1 warning`. Подробности в `README.md`.

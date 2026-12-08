# Жизненный цикл агента

Два поля. `desired_state` задаёт оператор. `actual_state` пишет worker. Модель эти поля не меняет.

Желаемые: `DISABLED`, `IDLE`, `PAUSED`, `DRAINING`.

Фактические: `DISABLED`, `STARTING`, `IDLE`, `RUNNING`, `PAUSING`, `PAUSED`, `DRAINING`, `STOPPING`, `ERROR`, `OFFLINE`.

`OFFLINE` зарезервирован. Старт worker не оставляет его: он сразу ставит состояние из желаемого. `IDLE` после рестарта становится `STARTING` и только следующим тиком — `IDLE`. `DISABLED` остаётся `DISABLED`.

## Команды

| Команда | Смысл |
| --- | --- |
| enable | Из `DISABLED`, `ERROR`, `OFFLINE` в desired `IDLE`, actual `STARTING`. Из `DRAINING` сразу `IDLE`. Из `PAUSED` отказано: нужен resume. |
| disable | Немедленный `DISABLED`, если агент не занят. Если `RUNNING` или `PAUSING`: desired `DISABLED`, actual `STOPPING`, у задачи `cancel_requested`. |
| pause | С `RUNNING` в `PAUSING`. Worker доходит до `guard`, вызывает `interrupt`, ставит задачу `paused` и агента `PAUSED`. |
| resume | С `PAUSED` в `IDLE`/`IDLE`. Следующий тик снова берёт приостановленную задачу и шлёт `Command(resume=True)`. |
| graceful_stop | Новых задач нет. Текущая дописывается. Потом actual `DRAINING`. |
| force_stop | Desired не меняется. Текущая задача отменяется на границе шага. Уже отправленный HTTP к модели не обрывается. |

После задачи worker вызывает `settle_after_task`: `STOPPING`/`RUNNING`/`PAUSING` переходят в спокойное состояние, которое совпадает с desired.

Взять задачу можно только если desired и actual оба `IDLE`, kill switch выключен, анализ сервиса включён, зависимости в `succeeded`, тип задачи агенту разрешён, а `assigned_agent_id` пуст или равен этому агенту.

Отключённый агент не получает задач и не включается рестартом. Это проверяет `test_disabled_agent_survives_restart_and_takes_no_task`.

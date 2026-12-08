# Очередь

Реализовано в `FarmStore.claim_next`.

Одна транзакция блокирует строку агента `FOR UPDATE`, затем выбирает задачу `FOR UPDATE OF t SKIP LOCKED`. Два worker не получают одну и ту же строку. Условия выдачи описаны в `agent-lifecycle.md`.

Аренда: `lease_expires_at = now() + lease`. На каждом `guard` аренда продлевается. Чужие просроченные `running` помечаются `interrupted` с ошибкой `lease_expired`. Задачи, которые этот процесс ещё исполняет, не трогаются.

Старт worker: все `claimed` и `running` становятся `interrupted` с причиной `worker_restart`. Выход сохраняется. Задача сама не перезапускается. Её можно переназначить.

Отмена `pending` и `awaiting_approval` сразу ставит `cancelled`. Отмена `running` ставит флаг; исполнитель заканчивает шаг и пишет уже сохранённый `output`.

Переназначение разрешено из `pending`, `paused`, `interrupted`, `failed` на агента, который принимает тип и не `DISABLED`.

Идемпотентность: повторный `idempotency_key` возвращает существующую строку.

Приоритет: больше `priority`, раньше `created_at`.

Зависимость блокирует выдачу, пока родитель не `succeeded`.

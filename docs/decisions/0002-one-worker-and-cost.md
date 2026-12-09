# ADR 0002: One worker, and an unknown price is not zero

Status: accepted (2026-12-08)

## Russian

Ферма рассчитана на один процесс worker. Очередь берёт задачу через `FOR UPDATE SKIP LOCKED` и аренду, этого достаточно, чтобы два вызова `claim_next` не получили одну и ту же строку. Это не режим из двух живых worker: аренда истекает, второй процесс может пометить чужую задачу `interrupted`, пока первый ещё внутри HTTP-вызова модели. Такой вызов ферма оборвать не может. Поэтому второй worker рядом с первым не запускаем.

Рестарт единственного worker сохраняет `output` и ставит `running`/`claimed` в `interrupted`. Так задача не начинается заново сама. Пауза оператора остаётся `paused` и продолжается новым процессом из `PostgresSaver` с тем же `thread_id`.

Цена вызова пишется только если провайдер её вернул (`response_cost`). Иначе в журнале `cost_known = false`, а в API `cost_micro` равен `null`. Ноль означает, что провайдер назвал нулевую цену.

## Decision

- Document and enforce one worker process. Do not claim multi-worker operation.
- Keep operator pause on `PostgresSaver`. Do not auto-replay a task after a crash.
- Store provider cost only when the provider returns it.

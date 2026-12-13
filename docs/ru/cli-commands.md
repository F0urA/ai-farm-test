# Команды CLI

Общий реестр: `src/aifarm/cli/registry.py`. Недоступная команда печатает причину и ничего не меняет.

| Команда | Состояние | Что делает |
| --- | --- | --- |
| /help | есть | Список команд и пометка available |
| /status /doctor /version | есть | `/health`, `/api/v1/control`, heartbeat worker |
| /clear /refresh /settings /config | есть | Экран, кэш имён, локальные настройки без токена |
| /exit | есть | Выход из клиента |
| /agents /agent | есть | Таблица и выбор контекста. Контекст не запускает задачу |
| /enable /disable /pause /resume | есть | `POST /agents/{id}/commands`. Печатается ответ сервера |
| /clone /delete | есть | Клон выключен. Удаление после подтверждения |
| /create | есть | Мастер. Агент создаётся выключенным |
| /restart | нет | У API нет отдельного restart |
| /tasks /task /queue /cancel /results | есть | Очередь, карточка, отмена |
| /history /events | есть | Аудит. `/events` показывает строки новее предыдущего вызова |
| /models /model | есть | `/model` — мастер провайдера диалога. `/model agent` меняет одну карточку. Ключ не печатается |
| /providers | есть | Каталог API и подписок и сохранённые подключения. `remove` удаляет секрет |
| /budget /usage | есть | `GET /api/v1/usage`. Неизвестная цена не показывается как ноль |
| /services /profiles | есть | Списки |
| /profile | есть | Сначала preview, применение только после подтверждения |
| /logs | нет | Журналов процесса API не отдаёт. Смотрите /history |
| /approvals | есть | Список подтверждений |
| /stop | есть | Kill switch после ввода `stop` |
| /new /sessions /session /rename /export | есть | Локальные сессии диалога, не checkpoint LangGraph |

Примеры:

```text
/agents
/enable security-research
/tasks pending
/profile standby
/usage
```

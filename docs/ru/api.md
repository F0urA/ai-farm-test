# HTTP API

Префикс `/api/v1`. Кроме `/health` и `POST /api/v1/session`, нужен `Authorization: Bearer <FARM_API_TOKEN>`.

Панель открывается на `GET /`. Имя на форме фиксировано: `operator`. Пароль — тот же токен. После входа панель хранит его в памяти вкладки.

| Метод | Путь | Назначение |
| --- | --- | --- |
| GET | `/` | Панель: вход и подключение LLM. |
| GET | `/health` | `{"status":"ok","version":"..."}`, без токена. При ошибке БД — 503. |
| POST | `/api/v1/session` | Вход панели. `{"username":"operator","password":"<токен>"}`. В аудит пароль не пишется. |
| GET | `/metrics` | Prometheus. |
| GET, POST | `/api/v1/agents` | Список и создание. Новый агент `DISABLED`. |
| GET, PATCH, DELETE | `/api/v1/agents/{id}` | Карточка, смена модели и лимитов, мягкое удаление. |
| POST | `/api/v1/agents/{id}/clone` | Копия в `DISABLED`. |
| POST | `/api/v1/agents/{id}/commands` | `{"command":"enable\|disable\|pause\|resume\|graceful_stop\|force_stop"}`. |
| GET, POST | `/api/v1/tasks` | Список и создание. |
| GET | `/api/v1/tasks/{id}` | Карточка, включая `output`. |
| POST | `/api/v1/tasks/{id}/cancel` | Отмена. |
| POST | `/api/v1/tasks/{id}/reassign` | `{"agent_id":"..."}`. |
| GET, POST | `/api/v1/services` | Реестр. `root_path` только внутри разрешённых корней. |
| POST | `/api/v1/services/{id}/analysis` | `{"enabled":true\|false}`. |
| GET | `/api/v1/profiles` | Профили из БД. |
| GET | `/api/v1/profiles/{name}/preview` | Какие команды применит профиль. Ничего не меняет. |
| POST | `/api/v1/profiles/{name}/apply` | Применить через жизненный цикл. Повторный вызов идемпотентен. |
| GET | `/api/v1/usage` | Токены и цена по ферме, агентам, моделям и задачам. `cost_micro: null`, если цена неизвестна. |
| GET | `/api/v1/models` | Каталог провайдеров и диалог без ключа. |
| GET | `/api/v1/connections` | Каталог и сохранённые подключения без секретов. |
| POST | `/api/v1/connections` | Сохранить ключ или уже полученный вход. `api_key` только на запись. |
| DELETE | `/api/v1/connections/{id}` | Удалить подключение и его секрет. |
| POST | `/api/v1/connections/{id}/use` | Сделать сохранённое подключение моделью диалога. Секрет не возвращается. |
| POST | `/api/v1/connections/sign-in` | Старт, опрос, обмен кода и завершение входа. Токен в ответ не входит. |
| GET | `/api/v1/connections/{id}/models` | Список моделей сохранённым секретом. |
| PUT | `/api/v1/models/dialogue` | Сохранить модель диалога. Поле `api_key` только на запись. |
| POST | `/api/v1/models/check` | Короткий живой запрос «pong». |
| POST | `/api/v1/consult` | Объяснить снимок фермы. Не меняет агентов и задачи. 409, если модель не настроена. `stream: true` — SSE. |
| GET | `/api/v1/findings` | Находки. |
| GET | `/api/v1/patches` | Патчи и вердикт проверки. |
| GET | `/api/v1/approvals` | Ожидающие и решённые. |
| POST | `/api/v1/approvals/{id}` | `{"decision":"approve\|reject"}`. |
| GET | `/api/v1/audit` | Последние события. |
| GET | `/api/v1/control` | Kill switch, автономность, режим и явные пределы (один worker, HTTP модели не обрывается). |
| POST | `/api/v1/control/kill` | Включить kill switch. |
| POST | `/api/v1/control/resume` | Снять kill switch. Выключенные агенты не включаются. |

Ошибки: `{"detail":"..."}`. 401 токен, 403 политика, 404 нет строки, 409 недопустимый переход.

Создание агента не принимает `desired_state`. Состояние меняется только командой.

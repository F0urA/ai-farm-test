# AI Farm

Управляющее ядро для нескольких ИИ-агентов, которые разбирают **свои** лабораторные сервисы. Версия 0.4.0.

Ферма не является средством атаки. Она читает дерево сервиса, готовит правку в отдельном git worktree и проверяет её тестами этого сервиса. Каталог сервиса она не переписывает.

## Что уже работает

- REST API и отдельный процесс worker.
- PostgreSQL: агенты, очередь, находки, патчи, бюджет, аудит.
- Жизненный цикл агента: желаемое и фактическое состояние, включение, выключение, пауза, мягкая остановка, принудительная остановка. Команды сравнивают состояние в базе, чтобы две одновременные команды не затирали друг друга.
- Профиль идёт через те же команды. Работающий агент при Standby становится `STOPPING` и отменяется на границе шага, а не мгновенно `DISABLED`.
- Очередь с `FOR UPDATE SKIP LOCKED`, отменой, переназначением и восстановлением после старта worker. Поддерживается один процесс worker.
- Ведущая модель ставит задачи известного типа исполнителям. Код проверяет тип, сервис и что агент включён, и только потом создаёт задачу. Оболочку и kill switch она не получает.
- Шлюз моделей: LiteLLM. Диалог настраивается через `/model` и хранит ключ только на сервере, вне ответов API. Живой провайдер в этой поставке не вызывался: ключа не было.
- Три исполнителя из конфигурации: разбор кода, правка в worktree, проверка `unittest` без модели.
- Семь профилей. `traffic_monitoring` ничего не включает: агентов трафика в этой версии нет.
- Глобальный kill switch. API при этом отвечает.
- Тесты на PostgreSQL 16.
- Терминальный клиент `aifarm`: REPL, slash-команды, подключение к API. Он не открывает базу и не останавливает worker. Описание: [docs/ru/cli.md](docs/ru/cli.md).

## Чего нет

Веб-интерфейса, Redis, Kubernetes, векторного поиска, Tulip, Suricata, Zeek, WAF, внешних CLI (Codex, Claude Code и других), RBAC и второго процесса worker. Semgrep в образ не ставится: без бинарника он сообщает, что сканирования не было. Подписка на чат не является ключом API.

Остановка фермы не останавливает защищаемые сервисы: их нет в `docker-compose.yml`.

## Запуск на Linux

Нужны Docker Engine, Docker Compose v2 и Git.

```bash
cp .env.example .env
# впишите FARM_API_TOKEN и, когда будете готовы, LLM_BASE_URL, LLM_API_KEY, LLM_MODEL
docker compose up --build
```

API: `http://<хост>:8080`. Заголовок: `Authorization: Bearer <FARM_API_TOKEN>`.

Проверка без модели:

```bash
curl -s http://127.0.0.1:8080/health
```

Дальше: `POST /api/v1/profiles/balanced/apply`, затем `POST /api/v1/tasks` с типом `research_service` и id сервиса `synthetic`. Worker подхватит задачу. Без `LLM_BASE_URL` вызов модели завершится явной ошибкой, а не выдуманным ответом.

Подробности: [docs/ru/deployment.md](docs/ru/deployment.md), [docs/ru/api.md](docs/ru/api.md).

## Текущее состояние

Репозиторий: [github.com/F0urA/ai-farm](https://github.com/F0urA/ai-farm), ветка `main`. Код ядра 0.1.0 в Git. Это управляющий слой и три исполнителя на учебном сервисе, не готовая ферма для соревнования.

Проверено:

- На Windows, Python 3.12.10 и PostgreSQL 16.15: `27 passed, 1 skipped, 1 warning`. Пропущен вызов настоящего провайдера: `LLM_BASE_URL` не задан. Локальный совместимый сервер в `test_gateway.py` проверяет только протокол LiteLLM. Предупреждение — `DeprecationWarning` внутри LiteLLM про event loop.
- На Ubuntu 24.04 в GitHub Actions job `pytest on Ubuntu` тот же набор тестов прошёл. Прогон: [actions/runs/48034504205](https://github.com/F0urA/ai-farm/actions/runs/48034504205).
- Образ в том же прогоне собрался. База — `python:3.12-slim` (Debian). PostgreSQL в Compose стал healthy, контейнеры `api` и `worker` перешли в Started.
- На этой Ubuntu (`192.168.76.133`, Docker 29.9.2, Compose 5.7) `docker compose up --build` поднял стек. `GET /health` вернул `{"status":"ok"}`. Журнал `api`: migrate, seed, uvicorn на `0.0.0.0:8080`. Приёмка: `api`, `worker` и `postgres` в running, 401 без токена, сервис `synthetic`, семь профилей, kill switch не гасит `/health`. Профиль `balanced` и задача `research_service` без `LLM_BASE_URL` завершились явной ошибкой `LLM_BASE_URL is not set`. SHA-256 `fixtures/synthetic_service/app/records.py` совпал с копией в образе.
- Там же pytest в образе Python 3.12 против отдельного PostgreSQL 16: `27 passed, 1 skipped, 1 warning in 7.44s`. Пропуск и предупреждение те же, что на Windows.

Образ Postgres на этой машине — уже лежавший `postgres:16-alpine`, повешенный на тег `postgres:16`. Официальный слой Debian `postgres:16` (119 МБ) отсюда не скачивается: containerd зависает на записи blob. В `docker-compose.yml` по-прежнему `postgres:16`.

Не проверено:

- Повторный job Compose в GitHub Actions. Прошлый прогон не снял журналы: `FARM_API_TOKEN` был только на шаге сборки. В workflow токен теперь на весь job, плюс `docker logs`, если Compose не стартует. Этот файл ещё не прогнан в Actions.
- Сценарий с настоящим ключом модели.
- Пауза и продолжение полной задачи через `PostgresSaver`. Межпроцессное возобновление проверено только на маленьком графе LangGraph и SqliteSaver.

## Что ещё тестировать и дорабатывать

Запуск на этой машине закрыт. Дальше по тому же списку.

1. Прогнать исправленный job Compose в GitHub Actions и убедиться, что `/health` и smoke зелёные, а при падении есть журналы.
2. Один прогон с `LLM_BASE_URL`, `LLM_API_KEY` и `LLM_MODEL`. Тест `test_live_provider_when_configured` сейчас честно пропускается. Подписка на чат ключом API не является.
3. Пауза задачи на границе шага и продолжение после нового процесса worker через `PostgresSaver`, не только спайк на SQLite.
4. Профиль, применённый к уже работающему агенту: сейчас он не отменяет текущую задачу. Это надо либо сделать, либо оставить явным ограничением и покрыть тестом.
5. Денежный бюджет. Жёстко ограничиваются токены. Стоимость в деньгах пишется только если её вернул провайдер.
6. Semgrep в образ не входит и правила из сети не качает. Имеет смысл добавлять его только вместе с локальным набором правил.
7. После стабильного Compose: агенты трафика так, чтобы сбор трафика жил отдельно от агента; RBAC вместо одного токена; лента событий; интерфейс. Kubernetes, второй агентный фреймворк, векторный поиск и прокси LiteLLM по-прежнему не берём без отдельного решения.

## Тесты на машине разработки

Нужен PostgreSQL 16 и Python 3.12.

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
DATABASE_URL=postgresql://aifarm@127.0.0.1:5432/aifarm .venv/bin/pytest
```

Фактический прогон 2026-12-08 на Windows, Python 3.12.10, PostgreSQL 16.15, порт 54329:

`27 passed, 1 skipped, 1 warning in 11.94s`

Пропущен `test_live_provider_when_configured`: переменной `LLM_BASE_URL` не было. Локальный совместимый сервер в `test_gateway.py` — это не проверка настоящего провайдера. Предупреждение — `DeprecationWarning` внутри LiteLLM про event loop.

Docker на Windows-машине, где писался этот абзац, не установлен. Прогон Compose и pytest на Ubuntu описан выше.

## Документы

Русский текст в `docs/ru/`, английский в `docs/en/`. Архитектурное решение: [docs/decisions/0001-runtime.md](docs/decisions/0001-runtime.md).

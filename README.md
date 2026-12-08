# AI Farm

Управляющее ядро для нескольких ИИ-агентов, которые разбирают **свои** лабораторные сервисы. Версия 0.1.0.

Ферма не является средством атаки. Она читает дерево сервиса, готовит правку в отдельном git worktree и проверяет её тестами этого сервиса. Каталог сервиса она не переписывает.

## Что уже работает

- REST API и отдельный процесс worker.
- PostgreSQL: агенты, очередь, находки, патчи, бюджет, аудит.
- Жизненный цикл агента: желаемое и фактическое состояние, включение, выключение, пауза, мягкая остановка, принудительная остановка.
- Очередь с `FOR UPDATE SKIP LOCKED`, отменой, переназначением и восстановлением после старта worker.
- Один runtime на задачу: LangGraph. Оркестратор фермы — обычный код, не модель.
- Шлюз моделей: LiteLLM к любому OpenAI-совместимому endpoint.
- Три исполнителя из конфигурации: разбор кода, правка в worktree, проверка `unittest` без модели.
- Семь профилей. `traffic_monitoring` ничего не включает: агентов трафика в этой версии нет.
- Глобальный kill switch. API при этом отвечает.
- Тесты на PostgreSQL 16.

## Чего в 0.1.0 нет

Интерфейс, Redis, Kubernetes, векторный поиск, Tulip, Suricata, Zeek, SSH, WAF, внешние CLI (Codex, Claude Code, Grok и другие), RBAC на несколько человек. Semgrep в образ не ставится: инструмент есть, без бинарника он сообщает, что сканирования не было. Правила из сети не скачиваются.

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

Docker на этой машине не установлен. `docker compose up` здесь не запускался.

## Документы

Русский текст в `docs/ru/`, английский в `docs/en/`. Архитектурное решение: [docs/decisions/0001-runtime.md](docs/decisions/0001-runtime.md).

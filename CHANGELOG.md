# Журнал

## 0.1.0 — 2026-12-08

Первое ядро.

- API, worker, PostgreSQL, жизненный цикл, очередь, kill switch, профили.
- LangGraph как runtime одной задачи. LiteLLM как шлюз к OpenAI-совместимому endpoint.
- Исполнители: разбор кода, правка в worktree, проверка unittest без модели.
- Учебный сервис с одним дефектом проверки доступа. Каталог сервиса ферма не переписывает.
- Тесты: 27 passed, 1 skipped. Живой провайдер не вызывался.
- На Ubuntu `192.168.76.133` Compose поднял API: `/health` отвечает `ok`, приёмка control plane прошла. Задача без `LLM_BASE_URL` падает явной ошибкой.
- Старт: миграция схемы под advisory lock, `restart: on-failure` у api и worker. В Actions токен Compose задан на весь job.

Не входит: интерфейс, трафик, Redis, Kubernetes, внешние CLI, RBAC.

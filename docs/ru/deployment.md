# Развёртывание

Цель — отдельная Linux-ВМ. Windows использовался только для разработки и pytest.

## Compose

`docker-compose.yml` поднимает `postgres` (образ `postgres:16`), `api` и `worker`. Общий том `farmdata` — снимки и worktree. Том `pgdata` — данные Postgres. Фикстура запечена в образ (`FARM_FIXTURE_DIR`). Защищаемых сервисов в файле нет.

Обязательная переменная: `FARM_API_TOKEN`. Без неё Compose не стартует (`:?`).

```bash
cp .env.example .env
docker compose up --build
```

На машине разработки Docker не установлен, поэтому Compose здесь не поднимался. Проверка вынесена в GitHub Actions: `.github/workflows/ubuntu-deploy.yml` на `ubuntu-24.04`. Один job гоняет pytest против PostgreSQL 16. Второй собирает образ (база `python:3.12-slim`, это Debian) и делает `docker compose up`, затем проверяет `/health`, засев сервиса `synthetic`, профили и kill switch.

## Что должно быть на ВМ

Docker Engine, Compose v2, исходящий доступ к registry образов и, для живой модели, к `LLM_BASE_URL`. Git внутри образа ставится пакетом. На хосте Git нужен, чтобы забрать репозиторий фермы.

Каталог данных переживает перезапуск контейнера через том. Копия БД — штатными средствами Postgres (`pg_dump`). Скрипта резервного копирования в репозитории нет.

## Локальный Postgres для тестов

Для прогона 2026-12-08 использовались официальные бинарники EDB `postgresql-16.15-5-windows-x64-binaries.zip` (SHA-256 `43bb45f173a6f08cf1d29a97a6d8deb119e8e8093a24c00d2d1001a0ccaa8281`), `initdb` с `--auth=trust`, порт 54329. Это не часть поставки и в Git не входит.

## Версии, с которыми шли тесты

Python 3.12.10. Пакеты зафиксированы в `requirements.lock` (вывод `pip freeze`, uv на машине не было). Крупные: FastAPI 0.165.2, Pydantic 2.14.4, psycopg 3.3.9, LangGraph 1.2.25, LiteLLM 1.112.3, pytest 9.2.0.

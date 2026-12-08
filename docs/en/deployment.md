# Deployment

The target is a separate Linux VM. Windows was used only for development and pytest.

## Compose

`docker-compose.yml` starts `postgres` (image `postgres:16`), `api`, and `worker`. Volume `farmdata` holds snapshots and worktrees. Volume `pgdata` holds PostgreSQL. The fixture is baked into the image (`FARM_FIXTURE_DIR`). Defended services are not in the file.

Required variable: `FARM_API_TOKEN`. Without it Compose refuses to start (`:?`).

```bash
cp .env.example .env
docker compose up --build
```

Docker is not installed on the development machine, so Compose was not started there. The check lives in GitHub Actions: `.github/workflows/ubuntu-deploy.yml` on `ubuntu-24.04`. One job runs pytest against PostgreSQL 16. The other builds the image (`python:3.12-slim`, which is Debian) and runs `docker compose up`, then checks `/health`, the seeded `synthetic` service, the profiles, and the kill switch.

## What the VM needs

Docker Engine, Compose v2, outbound access to the image registry and, for a live model, to `LLM_BASE_URL`. Git is installed in the image. The host needs Git to clone the farm repository.

The data directory survives a container restart through the volume. Database copies are ordinary PostgreSQL backups (`pg_dump`). This repository has no backup script.

## Local PostgreSQL for tests

The 2026-12-08 run used the official EDB binaries `postgresql-16.15-5-windows-x64-binaries.zip` (SHA-256 `43bb45f173a6f08cf1d29a97a6d8deb119e8e8093a24c00d2d1001a0ccaa8281`), `initdb` with `--auth=trust`, port 54329. That install is not part of the deliverable and is not in Git.

## Versions used by the tests

Python 3.12.10. Packages are pinned in `requirements.lock` (`pip freeze`; uv was not installed). Notable: FastAPI 0.165.2, Pydantic 2.14.4, psycopg 3.3.9, LangGraph 1.2.25, LiteLLM 1.112.3, pytest 9.2.0.

"""Idempotent seed for profiles, the lab fixture, and template agents."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import yaml
from psycopg.errors import UniqueViolation

from aifarm.config import Settings
from aifarm.domain.schemas import Service
from aifarm.services.manager import AgentManager
from aifarm.storage.store import FarmStore

# Held while api and worker seed the same database at startup.
_SEED_LOCK = 84261001

PACKAGE = Path(__file__).resolve().parent
FIXED_TEST = ["python", "-m", "unittest", "discover", "-s", "tests", "-q"]


def seed(store: FarmStore, settings: Settings) -> None:
    with store.pool.connection() as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_SEED_LOCK,))
        conn.commit()
        try:
            _profiles(store)
            _service(store, settings)
            _agents(store, settings)
            if settings.farm_token_limit is not None and store.get_flag("farm_token_limit") is None:
                store.set_flag("farm_token_limit", settings.farm_token_limit)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_SEED_LOCK,))
            conn.commit()


def _profiles(store: FarmStore) -> None:
    for path in sorted((PACKAGE / "profiles").glob("*.yaml")):
        body = yaml.safe_load(path.read_text(encoding="utf-8"))
        store.upsert_profile(body["name"], body)


def _service(store: FarmStore, settings: Settings) -> None:
    if store.get_service_by_name("synthetic") is not None:
        return
    try:
        _insert_synthetic(store, settings)
    except UniqueViolation:
        return


def _insert_synthetic(store: FarmStore, settings: Settings) -> None:
    store.insert_service(
        Service(
            id=uuid4(),
            name="synthetic",
            description="Local lab service with one intentional access-check defect.",
            stack="python",
            root_path=str(settings.fixture_dir.resolve()),
            test_command=FIXED_TEST,
            analysis_enabled=True,
        )
    )


def _agents(store: FarmStore, settings: Settings) -> None:
    specs = yaml.safe_load((PACKAGE / "builtins" / "agents.yaml").read_text(encoding="utf-8"))
    manager = AgentManager(store)
    existing = {agent.type_key for agent in store.list_agents(include_deleted=True) if agent.is_template}
    model = settings.llm_model or "unconfigured"
    for spec in specs:
        if spec["type_key"] in existing:
            continue
        spec = dict(spec)
        spec["model"] = model
        spec["fallback_model"] = settings.llm_fallback_model or None
        try:
            manager.create(spec, is_template=True)
        except UniqueViolation:
            continue

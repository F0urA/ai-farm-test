"""Entry points: python -m aifarm api | python -m aifarm worker"""

from __future__ import annotations

import logging
import sys

import uvicorn

from aifarm.api.app import create_app
from aifarm.config import Settings
from aifarm.models.gateway import LiteLLMGateway, MissingModel
from aifarm.runtime.box import choose_box
from aifarm.runtime.runner import TaskRunner
from aifarm.seed import seed
from aifarm.services.farmlog import install
from aifarm.storage.store import FarmStore
from aifarm.worker import Worker, run_forever


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    log = logging.getLogger("aifarm")
    command = (argv or sys.argv)[1] if len(argv or sys.argv) > 1 else "api"
    settings = Settings.from_env()
    store = FarmStore(settings.database_url)
    install(store)
    log.info("starting %s", command)
    log.info("migrating schema")
    store.migrate()
    log.info("seeding")
    seed(store, settings)
    if command == "api":
        log.info("listening on %s:%s", settings.host, settings.port)
        uvicorn.run(create_app(settings, store), host=settings.host, port=settings.port)
        return
    if command == "worker":
        model = (
            LiteLLMGateway(settings.llm_base_url, settings.llm_api_key)
            if settings.llm_base_url
            else MissingModel()
        )
        checkpointer, _ctx = open_checkpointer(settings.database_url)
        runner = TaskRunner(store, model, settings.data_dir, checkpointer, box_factory=choose_box)
        run_forever(Worker(store, runner, lease_seconds=settings.lease_seconds), settings.poll_interval_seconds)
        return
    raise SystemExit(f"unknown command {command}")


def open_checkpointer(database_url: str):
    from langgraph.checkpoint.postgres import PostgresSaver

    factory = PostgresSaver.from_conn_string(database_url)
    if hasattr(factory, "__enter__"):
        saver = factory.__enter__()
        saver.setup()
        return saver, factory
    factory.setup()
    return factory, None


if __name__ == "__main__":
    main()

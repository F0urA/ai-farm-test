import os

import pytest

from aifarm.storage.store import FarmStore


@pytest.fixture(scope="session")
def database_url():
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        pytest.skip("DATABASE_URL is not set; PostgreSQL tests are skipped")
    return url


@pytest.fixture
def store(database_url):
    farm = FarmStore(database_url)
    farm.migrate()
    farm.reset()
    yield farm
    farm.close()

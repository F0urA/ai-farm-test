"""Process settings. Secrets come from the environment, never from the repository."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


class Settings(BaseModel):
    database_url: str
    api_token: str
    data_dir: Path
    fixture_dir: Path
    host: str = "0.0.0.0"
    port: int = 8080
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_fallback_model: str = ""
    farm_token_limit: int | None = None
    poll_interval_seconds: float = 0.5
    lease_seconds: int = 30
    allowed_roots: list[Path] = Field(default_factory=list)

    @classmethod
    def from_env(cls) -> "Settings":
        root = Path(__file__).resolve().parents[2]
        data_dir = Path(os.environ.get("FARM_DATA_DIR", root / "var"))
        fixture_dir = Path(os.environ.get("FARM_FIXTURE_DIR", root / "fixtures" / "synthetic_service"))
        token_limit = os.environ.get("FARM_TOKEN_LIMIT", "").strip()
        settings = cls(
            database_url=os.environ["DATABASE_URL"],
            api_token=os.environ["FARM_API_TOKEN"],
            data_dir=data_dir,
            fixture_dir=fixture_dir,
            host=os.environ.get("FARM_HOST", "0.0.0.0"),
            port=int(os.environ.get("FARM_PORT", "8080")),
            llm_base_url=os.environ.get("LLM_BASE_URL", "").strip(),
            llm_api_key=os.environ.get("LLM_API_KEY", "").strip(),
            llm_model=os.environ.get("LLM_MODEL", "").strip(),
            llm_fallback_model=os.environ.get("LLM_FALLBACK_MODEL", "").strip(),
            farm_token_limit=int(token_limit) if token_limit else None,
            poll_interval_seconds=float(os.environ.get("FARM_POLL_SECONDS", "0.5")),
            lease_seconds=int(os.environ.get("FARM_LEASE_SECONDS", "30")),
        )
        settings.allowed_roots = [fixture_dir.resolve(), data_dir.resolve()]
        if not settings.api_token:
            raise RuntimeError("FARM_API_TOKEN is empty")
        return settings

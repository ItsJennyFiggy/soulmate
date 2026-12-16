from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SOULMATE_", env_file=".env", extra="ignore")

    # paths
    data_dir: Path = Path("./data")
    rules_path: Path = Path("./config/rules.yaml")
    slskd_complete_dir: Path = Path("/data/slskd/complete")
    staging_dir: Path = Path("/data/soulmate/staging")
    quarantine_dir: Path = Path("/data/soulmate/quarantine")
    library_dir: Path = Path("/data/media/music")

    # behaviour
    dry_run: bool = True
    mock: bool = False  # SOULMATE_MOCK=1: canned slskd/MB/lyrics/LLM, no network
    log_level: str = "INFO"
    debug: bool = False
    port: int = 8091
    samples: int = 5
    budget_usd_monthly: float = 25.0

    # mistral chat provider
    mistral_api_key: str | None = None
    mistral_base_url: str = "https://api.mistral.ai/v1"
    mistral_model: str = "deepseek-v4-1-flash-1017"
    mistral_model_strong: str | None = None
    mistral_input_price_per_mtok: float = 0.30
    mistral_output_price_per_mtok: float = 1.20
    request_timeout_s: float = 60.0

    # systemone provider (any /v1/systemone endpoint)
    systemone_base_url: str | None = None
    systemone_model: str | None = None

    # hosted jev provider
    jev_api_key: str | None = None
    jev_base_url: str = "https://api.typesafe.ai/v1"
    jev_model: str = "jev-latest"

    # slskd
    slskd_base_url: str = "http://localhost:5030"
    slskd_api_key: str | None = None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "soulmate.db"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    from app import mock as mockmod

    mockmod.set_enabled(s.mock)
    return s

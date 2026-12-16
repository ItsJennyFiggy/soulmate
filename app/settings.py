from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Defaults match the original Mistral-hosted DeepSeek setup.
DEFAULT_CHAT_BASE_URL = "https://api.mistral.ai/v1"
DEFAULT_CHAT_MODEL = "deepseek-v4-1-flash-1017"
DEFAULT_CHAT_INPUT_PRICE_PER_MTOK = 0.30
DEFAULT_CHAT_OUTPUT_PRICE_PER_MTOK = 1.20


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

    # generic OpenAI-compatible chat provider ("chat"); defaults to Mistral.
    # Unset values fall back to the legacy SOULMATE_MISTRAL_* names below.
    chat_api_key: str | None = None
    chat_base_url: str | None = None
    chat_model: str | None = None
    chat_model_strong: str | None = None
    chat_input_price_per_mtok: float | None = None
    chat_output_price_per_mtok: float | None = None
    request_timeout_s: float = 60.0

    # legacy mistral names (kept working)
    mistral_api_key: str | None = None
    mistral_base_url: str | None = None
    mistral_model: str | None = None
    mistral_model_strong: str | None = None
    mistral_input_price_per_mtok: float | None = None
    mistral_output_price_per_mtok: float | None = None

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

    def model_post_init(self, __context) -> None:
        """Map the legacy SOULMATE_MISTRAL_* values onto the generic chat provider
        when the corresponding SOULMATE_CHAT_* value is unset."""
        self.chat_base_url = self.chat_base_url or self.mistral_base_url or DEFAULT_CHAT_BASE_URL
        self.chat_model = self.chat_model or self.mistral_model or DEFAULT_CHAT_MODEL
        self.chat_api_key = self.chat_api_key or self.mistral_api_key
        self.chat_model_strong = self.chat_model_strong or self.mistral_model_strong
        if self.chat_input_price_per_mtok is None:
            self.chat_input_price_per_mtok = (
                self.mistral_input_price_per_mtok
                if self.mistral_input_price_per_mtok is not None
                else DEFAULT_CHAT_INPUT_PRICE_PER_MTOK
            )
        if self.chat_output_price_per_mtok is None:
            self.chat_output_price_per_mtok = (
                self.mistral_output_price_per_mtok
                if self.mistral_output_price_per_mtok is not None
                else DEFAULT_CHAT_OUTPUT_PRICE_PER_MTOK
            )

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

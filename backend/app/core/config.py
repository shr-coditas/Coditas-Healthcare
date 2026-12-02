"""Application settings: one typed object read from the environment and the project-root `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """All configuration. Secrets are `SecretStr` so they never print in reprs or logs."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "dev"
    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg://healthcare:change-me@127.0.0.1:5434/healthcare"
    test_database_url: str = "postgresql+psycopg://healthcare:change-me@127.0.0.1:5434/healthcare_test"
    db_connect_timeout_s: int = 3
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    groq_api_key: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()

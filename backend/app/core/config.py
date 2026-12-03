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
    # Intake limits (specs/06 "M1 intake rules"); configurable, not constants.
    max_upload_bytes: int = 10 * 1024 * 1024
    max_pdf_pages: int = 15
    max_image_pixels: int = 25_000_000
    intake_deadline_s: float = 10.0
    intake_memory_cap_mb: int = 512
    # Text-extraction limits (specs/06 "M2 detailed design"). The deadline was raised from the initial 60 s to 120 s
    # after M2-AC10 measured 15-page scans at 44 to 75 s (docs/experiments/limits-validation.md, D16).
    extraction_deadline_s: float = 120.0
    extraction_memory_cap_mb: int = 1024
    ocr_page_timeout_s: float = 20.0
    render_dpi: int = 300
    max_render_pixels: int = 25_000_000
    sparse_text_min_chars: int = 30
    tesseract_cmd: str = ""  # env TESSERACT_CMD; empty = look on PATH
    # Supervisor (specs/01 §2.1): how often it looks for a queued run, and which function the worker process runs.
    supervisor_poll_interval_s: float = 1.0
    worker_target: str = "app.worker.extract:extract_document"
    # Where originals live (specs/01 ADR-06): outside `frontend/` and any served path, gitignored.
    storage_dir: Path = PROJECT_ROOT / "storage"

    @property
    def originals_dir(self) -> Path:
        """`storage/originals/`: one file per document, named by its random storage key."""
        return self.storage_dir / "originals"

    @property
    def upload_tmp_dir(self) -> Path:
        """`storage/tmp/`: in-flight uploads, on the same volume as `originals/` so the final move is atomic."""
        return self.storage_dir / "tmp"


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()

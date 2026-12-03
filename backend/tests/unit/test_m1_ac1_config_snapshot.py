"""M1-AC1: the run's config snapshot records limits and the commit, and never a secret."""

import json

from pydantic import SecretStr

from app.core.config import Settings
from app.pipeline.intake import IntakeLimits
from app.pipeline.upload import build_config_snapshot

CANARY_KEY = "gsk_CANARY_KEY_0123456789"
CANARY_PASSWORD = "CANARY-DB-PASSWORD"


def test_m1_ac1_config_snapshot_has_no_secrets() -> None:
    settings = Settings(
        groq_api_key=SecretStr(CANARY_KEY),
        database_url=f"postgresql+psycopg://u:{CANARY_PASSWORD}@127.0.0.1:5434/x",
        test_database_url=f"postgresql+psycopg://u:{CANARY_PASSWORD}@127.0.0.1:5434/x_test",
    )
    snapshot = build_config_snapshot(IntakeLimits.from_settings(settings))
    dumped = json.dumps(snapshot)
    assert CANARY_KEY not in dumped
    assert CANARY_PASSWORD not in dumped
    assert set(snapshot) == {"git_sha", "limits"}
    assert snapshot["limits"] == {
        "max_upload_bytes": 10 * 1024 * 1024,
        "max_pdf_pages": 15,
        "max_image_pixels": 25_000_000,
        "deadline_s": 10.0,
        "memory_cap_mb": 512,
    }

"""M2-AC11 support: the environment check finds TESSERACT_CMD the same way the backend does (environment, then .env)."""

from pathlib import Path

import pytest
from tools.env_check import dotenv_value, tesseract_command


def test_tesseract_command_reads_the_project_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TESSERACT_CMD", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("OTHER=1\nTESSERACT_CMD=C:/tools/tesseract.exe\n", encoding="utf-8")
    assert tesseract_command(env_file) == "C:/tools/tesseract.exe"


def test_environment_variable_wins_over_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESSERACT_CMD", "from-env")
    env_file = tmp_path / ".env"
    env_file.write_text("TESSERACT_CMD=from-file\n", encoding="utf-8")
    assert tesseract_command(env_file) == "from-env"


def test_empty_or_missing_value_falls_back_to_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TESSERACT_CMD", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("TESSERACT_CMD=\n", encoding="utf-8")
    assert tesseract_command(env_file) == "tesseract"
    assert tesseract_command(tmp_path / "does-not-exist") == "tesseract"


def test_dotenv_value_strips_quotes_and_ignores_other_keys(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text('A="quoted value"\nB=2\n', encoding="utf-8")
    assert dotenv_value("A", env_file) == "quoted value"
    assert dotenv_value("C", env_file) is None

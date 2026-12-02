"""M0-AC7: Docker Compose Postgres 16 config, secrets handling and the environment check's messages."""

import subprocess
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from tools.env_check import check_docker_daemon, check_tesseract, format_result

PROJECT_ROOT = Path(__file__).resolve().parents[3]
COMPOSE = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")


def test_m0_ac7_compose_uses_postgres_16_on_loopback_with_volume_and_healthcheck() -> None:
    assert "image: postgres:16" in COMPOSE
    assert '"127.0.0.1:${POSTGRES_PORT:-5434}:5432"' in COMPOSE
    assert "pgdata:/var/lib/postgresql/data" in COMPOSE and "healthcheck:" in COMPOSE


def test_m0_ac7_no_password_literal_in_compose() -> None:
    password_lines = [line for line in COMPOSE.splitlines() if "POSTGRES_PASSWORD:" in line]
    assert password_lines and all("${POSTGRES_PASSWORD" in line for line in password_lines)


def test_m0_ac7_env_file_is_not_tracked_and_template_exists() -> None:
    tracked = subprocess.run(["git", "ls-files", ".env"], cwd=PROJECT_ROOT,
                             capture_output=True, text=True, check=True).stdout
    assert tracked.strip() == ""
    assert (PROJECT_ROOT / ".env.example").exists()


def fake_run(returncode: int, stdout: str = "") -> object:
    """Runner stub returning a fixed result."""
    return lambda args: subprocess.CompletedProcess(args, returncode, stdout, "")


def test_m0_ac7_daemon_down_gives_actionable_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tools.env_check.shutil.which", lambda name: "docker")
    result = check_docker_daemon(fake_run(1))  # type: ignore[arg-type]
    assert not result.ok
    assert "Start Docker Desktop" in format_result(result)


def test_m0_ac7_missing_tesseract_is_reported_as_needed_from_m2() -> None:
    result = check_tesseract(fake_run(127))  # type: ignore[arg-type]
    assert not result.ok and result.needed_from == "M2" and "winget" in result.fix


@pytest.mark.db
def test_m0_ac7_test_database_exists(test_engine: Engine) -> None:
    with test_engine.connect() as connection:
        version = connection.execute(text("SHOW server_version")).scalar()
        name = connection.execute(text("SELECT current_database()")).scalar()
    assert str(version).startswith("16") and name == "healthcare_test"

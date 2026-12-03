"""M0-AC6: own git repository; staged-files check blocks .env files and non-synthetic documents."""

import subprocess
from pathlib import Path

import pytest
from tools.check_staged import find_violations

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def test_m0_ac6_project_is_its_own_git_repository() -> None:
    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=PROJECT_ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    assert Path(top).resolve() == PROJECT_ROOT.resolve()


@pytest.mark.parametrize("path", [".env", "backend/.env", ".env.local", ".env.production"])
def test_m0_ac6_env_files_are_blocked(path: str) -> None:
    assert find_violations([path])


@pytest.mark.parametrize("path", ["report.pdf", "docs/scan.PNG", "uploads/photo.jpeg", "backend/tests/data/real.pdf"])
def test_m0_ac6_documents_outside_synthetic_dir_are_blocked(path: str) -> None:
    assert find_violations([path])


@pytest.mark.parametrize(
    "path",
    [
        ".env.example",
        "backend/app/main.py",
        "specs/README.md",
        "backend/tests/data/synthetic/m0-tabular-p1.pdf",
        "backend/tests/data/synthetic/m0-tabular-p1.truth.json",
    ],
)
def test_m0_ac6_normal_and_synthetic_files_pass(path: str) -> None:
    assert find_violations([path]) == []

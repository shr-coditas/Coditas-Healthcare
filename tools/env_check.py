"""Environment check: reports each prerequisite as PASS/FAIL with the fix (M0 scope, M0-AC7).

Usage: python tools/env_check.py   (exit code 1 if anything required for the current milestone is missing)
"""

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

PROJECT_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class CheckResult:
    """Outcome of one prerequisite check."""

    name: str
    ok: bool
    detail: str
    fix: str = ""
    needed_from: str = "M0"


def run_command(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a command with a timeout; never raises for a missing program or a non-zero exit."""
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=20, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(args, returncode=127, stdout="", stderr="")


def check_python() -> CheckResult:
    """Python 3.12 or newer."""
    ok = sys.version_info >= (3, 12)
    return CheckResult("Python >= 3.12", ok, sys.version.split()[0], "Install Python 3.12+")


def check_node(run: Runner) -> CheckResult:
    """Node.js present (dashboard build)."""
    result = run(["node", "--version"])
    return CheckResult("Node.js", result.returncode == 0, result.stdout.strip() or "not found", "Install Node.js LTS")


def check_docker_daemon(run: Runner) -> CheckResult:
    """Docker CLI present and the daemon answering."""
    if shutil.which("docker") is None:
        return CheckResult("Docker daemon", False, "docker CLI not found", "Install Docker Desktop")
    result = run(["docker", "info", "--format", "{{.ServerVersion}}"])
    ok = result.returncode == 0 and bool(result.stdout.strip())
    detail = f"server {result.stdout.strip()}" if ok else "daemon not running"
    return CheckResult("Docker daemon", ok, detail, "Start Docker Desktop, wait until it says 'running', retry")


def check_compose(run: Runner) -> CheckResult:
    """Docker Compose v2 plugin present."""
    result = run(["docker", "compose", "version", "--short"])
    return CheckResult("Docker Compose", result.returncode == 0, result.stdout.strip() or "not found",
                       "Update Docker Desktop (Compose v2 is bundled)")


def dotenv_value(name: str, env_file: Path) -> str | None:
    """The value of `NAME=value` in a project `.env` file (no quotes handling beyond stripping), or None."""
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        key, separator, value = line.partition("=")
        if separator and key.strip() == name and value.strip():
            return value.strip().strip("\"'")
    return None


def tesseract_command(env_file: Path = PROJECT_ENV_FILE) -> str:
    """TESSERACT_CMD from the environment, else from the project `.env` (as the backend reads it), else PATH."""
    return os.environ.get("TESSERACT_CMD") or dotenv_value("TESSERACT_CMD", env_file) or "tesseract"


def check_tesseract(run: Runner) -> CheckResult:
    """Tesseract installed with English language data (needed from M2)."""
    result = run([tesseract_command(), "--list-langs"])
    fix = "winget install UB-Mannheim.TesseractOCR (then set TESSERACT_CMD if not on PATH)"
    if result.returncode != 0:
        return CheckResult("Tesseract + eng", False, "not installed / not found", fix, "M2")
    has_eng = "eng" in result.stdout.split()
    return CheckResult("Tesseract + eng", has_eng, "eng present" if has_eng else "eng data missing", fix, "M2")


def run_checks(run: Runner = run_command) -> list[CheckResult]:
    """All checks in display order."""
    return [check_python(), check_node(run), check_docker_daemon(run), check_compose(run), check_tesseract(run)]


def format_result(result: CheckResult) -> str:
    """One line per check; failures include the fix."""
    status = "PASS" if result.ok else "FAIL"
    line = f"{status:4}  {result.name:18} {result.detail}  (needed from {result.needed_from})"
    return line if result.ok else f"{line}\n      fix: {result.fix}"


def main(milestone: str = "M0") -> int:
    """Print every check; fail only on what the given milestone needs."""
    results = run_checks()
    for result in results:
        print(format_result(result))
    blocking = [r for r in results if not r.ok and r.needed_from <= milestone]
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "M0"))

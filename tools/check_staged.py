"""Pre-commit check (M0-AC6): refuse to commit secrets or documents that are not synthetic test data.

Run by .githooks/pre-commit (enable with: git config core.hooksPath .githooks). Exit code 1 blocks the commit.
"""

import subprocess
import sys
from pathlib import PurePosixPath

DOCUMENT_SUFFIXES = frozenset(
    {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp", ".heic", ".dcm"}
)
SYNTHETIC_DIR = PurePosixPath("backend/tests/data/synthetic")
ALLOWED_ENV_FILES = frozenset({".env.example"})


def is_env_file(path: PurePosixPath) -> bool:
    """True for `.env` and `.env.<anything>` except the committed template."""
    name = path.name
    return (name == ".env" or name.startswith(".env.")) and name not in ALLOWED_ENV_FILES


def is_unapproved_document(path: PurePosixPath) -> bool:
    """True for a PDF/image anywhere outside the synthetic dataset folder."""
    return path.suffix.lower() in DOCUMENT_SUFFIXES and SYNTHETIC_DIR not in path.parents


def find_violations(paths: list[str]) -> list[str]:
    """Return one human-readable reason per offending staged path."""
    reasons = []
    for raw in paths:
        path = PurePosixPath(raw)
        if is_env_file(path):
            reasons.append(f"{raw}: environment/secret file must not be committed")
        elif is_unapproved_document(path):
            reasons.append(f"{raw}: document/image outside {SYNTHETIC_DIR}/ (only synthetic data may be committed)")
    return reasons


def staged_paths() -> list[str]:
    """Paths added, copied, modified or renamed in the index."""
    output = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        capture_output=True, text=True, check=True,
    ).stdout
    return [line for line in output.splitlines() if line]


def main() -> int:
    """Print violations and return the exit code."""
    violations = find_violations(staged_paths())
    for reason in violations:
        print(f"BLOCKED {reason}")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())

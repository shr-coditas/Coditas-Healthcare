"""Small shared helpers (no I/O on documents, no DB)."""

import secrets
import subprocess
import uuid
from functools import lru_cache

from app.core.config import PROJECT_ROOT

LABEL_PREFIX = "doc-"
UNKNOWN_GIT_SHA = "unknown"


def new_label() -> str:
    """A generated document label: `doc-` plus 6 random hex characters (specs/03: never client-supplied)."""
    return f"{LABEL_PREFIX}{secrets.token_hex(3)}"


def parse_uuid(value: str) -> uuid.UUID | None:
    """The UUID the text stands for, or None if it is not one."""
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


@lru_cache
def git_sha() -> str:
    """The current commit (pipeline version for the config snapshot); `unknown` outside a git checkout."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=3, check=True
        )
    except (OSError, subprocess.SubprocessError):
        return UNKNOWN_GIT_SHA
    return done.stdout.strip() or UNKNOWN_GIT_SHA

"""M1-AC9: while an upload's intake open-test hangs, the API still answers (06 P7; re-run with the supervisor in M2).

Runs a real uvicorn process (so the event loop, thread pool and worker spawn are the real ones) whose intake target
never returns. The deadline kills it, and the upload ends as 503 `intake_unavailable`.
"""

import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
from alembic import command
from sqlalchemy import Engine

from tests.integration.test_m0_ac2_migrations import alembic_config
from tests.support import documents
from tests.support.api_env import empty_m1_tables, table_rows

pytestmark = pytest.mark.db

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEADLINE_S = 4.0
RESPONSIVE_S = 1.0


@dataclass
class Server:
    """A running test server and where it listens."""

    base_url: str
    process: subprocess.Popen[bytes]
    client: (
        httpx.Client
    )  # one shared client: building a client (SSL context) takes ~0.5 s on Windows, which is not API latency


@dataclass
class Upload:
    """An upload running in a background thread: its outcome is filled in when it finishes."""

    started: float = 0.0
    finished: float = 0.0
    response: httpx.Response | None = None
    thread: threading.Thread | None = field(default=None, repr=False)


def free_port() -> int:
    """A TCP port nobody is listening on right now."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_until_healthy(base_url: str, process: subprocess.Popen[bytes]) -> None:
    """Poll /health until the server answers; fail fast if the process died."""
    for _ in range(100):
        assert process.poll() is None, "test server exited early"
        try:
            if httpx.get(f"{base_url}/health", timeout=1).status_code == 200:
                return
        except httpx.TransportError:
            time.sleep(0.2)
    pytest.fail("test server did not become healthy")


@pytest.fixture
def server(test_engine: Engine, test_db_url: str, tmp_path: Path) -> Iterator[Server]:
    """uvicorn serving `tests.support.hung_intake_app` against the test DB and a throw-away storage directory."""
    command.upgrade(alembic_config(test_db_url), "head")
    empty_m1_tables(test_engine)
    port = free_port()
    env = {
        **os.environ,
        "DATABASE_URL": test_db_url,
        "STORAGE_DIR": str(tmp_path / "storage"),
        "INTAKE_DEADLINE_S": str(DEADLINE_S),
    }
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "tests.support.hung_intake_app:app",
        "--port",
        str(port),
        "--log-level",
        "warning",
    ]
    process = subprocess.Popen(cmd, cwd=BACKEND_DIR, env=env)
    base_url = f"http://127.0.0.1:{port}"
    try:
        wait_until_healthy(base_url, process)
        with httpx.Client(timeout=60) as client:
            yield Server(base_url, process, client)
    finally:
        process.terminate()
        process.wait(timeout=20)
        empty_m1_tables(test_engine)


def start_upload(server: Server, data: bytes) -> Upload:
    """POST a file in a background thread (the request blocks while the worker hangs)."""
    upload = Upload()

    def run() -> None:
        upload.started = time.monotonic()
        upload.response = server.client.post(f"{server.base_url}/documents", files={"file": ("x.pdf", data)})
        upload.finished = time.monotonic()

    upload.thread = threading.Thread(target=run)
    upload.thread.start()
    return upload


def timed_get(server: Server, path: str) -> tuple[int, float]:
    """(status, seconds) of a GET."""
    begin = time.monotonic()
    status = server.client.get(f"{server.base_url}{path}").status_code
    return status, time.monotonic() - begin


def timed_post_unsupported(server: Server) -> tuple[int, float]:
    """(status, seconds) of an upload that is refused by the type sniff, so it never reaches the intake lock."""
    begin = time.monotonic()
    files = {"file": ("x.pdf", b"MZ" + b"\x00" * 64)}
    status = server.client.post(f"{server.base_url}/documents", files=files).status_code
    return status, time.monotonic() - begin


def test_m1_ac9_api_responsive_during_hung_intake(server: Server, test_engine: Engine) -> None:
    """While one upload hangs in the worker, /health and a quickly refused upload answer in under a second.

    A second upload that DOES need the open-test waits behind the one-at-a-time intake lock (06 P4); that is the
    documented "a second upload queues" behaviour, so it is expected to finish only after the first was killed.
    """
    first = start_upload(server, documents.pdf_bytes(1))
    time.sleep(1.0)  # the first upload is now inside the hung worker
    second = start_upload(server, documents.pdf_bytes(2))
    time.sleep(0.5)
    assert first.response is None and second.response is None, "both uploads should still be in progress"

    assert timed_get(server, "/health")[0] == 200
    for _ in range(3):
        status, seconds = timed_get(server, "/health")
        assert (status, seconds < RESPONSIVE_S) == (200, True)
    status, seconds = timed_post_unsupported(server)
    assert (status, seconds < RESPONSIVE_S) == (415, True)
    assert first.response is None and second.response is None, "the checks above ran while the intake was still hung"

    for upload in (first, second):
        assert upload.thread is not None
        upload.thread.join(timeout=60)
    assert first.response is not None and second.response is not None
    assert [first.response.status_code, second.response.status_code] == [503, 503]
    assert first.response.json() == {"error": "intake_unavailable"}
    assert second.finished > first.finished, "the second upload queued behind the first"
    assert second.finished - first.started >= 2 * DEADLINE_S * 0.9

    rejected = [row for row in table_rows(test_engine, "audit_log") if row["action"] == "document_rejected"]
    assert sorted(row["detail"]["reason"] for row in rejected) == ["intake_unavailable"] * 2 + ["unsupported_type"]
    assert table_rows(test_engine, "documents") == []

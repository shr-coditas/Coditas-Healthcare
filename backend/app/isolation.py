"""Hard-timeout, confined worker execution: `run_isolated(...)` (ADR-19, 01 Â§2.1).

A function runs in a freshly `spawn`ed child process that is put into a Windows Job Object *before* it is allowed to
do anything. The supervisor (the caller) owns the deadline. Closing the job kills the worker and every process it
started, so a hung parser or a leaked `tesseract.exe` cannot outlive the deadline.

Contract, in the order the code performs it:
  1. create the job; start the worker with a scrubbed environment; the worker blocks on a `go` message
  2. assign the worker to the job BEFORE sending `go`; a failed assignment fails closed
  3. send `go`; wait on {pipe, process sentinel} with a timeout, never a blocking recv
  4. exactly one of: a result message, a typed error message, the worker dying, or the deadline ends the wait
  5. always close the job (kills the tree), then join the worker

Messages cross the pipe as length-capped JSON, never pickle: the worker handles hostile input, so the parent must
never unpickle bytes it sent. Only codes from a closed set are accepted; exception text is never forwarded.
"""

import contextlib
import importlib
import json
import logging
import multiprocessing as mp
import os
import sys
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from multiprocessing import connection
from multiprocessing.process import BaseProcess
from typing import Any

if sys.platform == "win32":
    from app import win_job

logger = logging.getLogger(__name__)

EXTRACTION_TIMEOUT = "extraction_timeout"
WORKER_MEMORY_EXCEEDED = "worker_memory_exceeded"
WORKER_CRASHED = "worker_crashed"
WORKER_ISOLATION_UNAVAILABLE = "worker_isolation_unavailable"
WORKER_PROTOCOL_ERROR = "worker_protocol_error"
WORKER_REPORTABLE_CODES = frozenset({WORKER_MEMORY_EXCEEDED, WORKER_CRASHED, WORKER_PROTOCOL_ERROR})

PipeEnd = Any  # `PipeConnection` on Windows, `Connection` elsewhere: no single importable name covers both
GO = b"go"
MB = 1024 * 1024
DEFAULT_MAX_MESSAGE_BYTES = 1 * MB
DEFAULT_ACTIVE_PROCESS_LIMIT = 3  # worker + one OCR child + one spare (ADR-19, tuned in M2)
POLL_INTERVAL_S = 0.1
JOIN_TIMEOUT_S = 5.0
ENV_LOCK = threading.Lock()
# Everything else (DATABASE_URL, API keys, *_PROXY, credentials, ...) is removed from the worker's environment.
WORKER_ENV_ALLOWLIST = frozenset(
    {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TESSERACT_CMD", "PYTHONUTF8"}
)


@dataclass(frozen=True)
class IsolatedResult:
    """Typed outcome of one isolated run. `error_code` is a code from the ADR-19 table, never free text."""

    ok: bool
    value: Any = None
    error_code: str | None = None
    exit_code: int | None = None


@dataclass
class WorkerHandle:
    """The supervisor's view of one worker: its process, its pipe end and the job confining it."""

    process: BaseProcess
    conn: PipeEnd
    job: int | None = None


class IsolationError(Exception):
    """The worker could not be confined; the run must not start (fail closed)."""


def failure(code: str, exit_code: int | None = None) -> IsolatedResult:
    """A failed result carrying only a typed code."""
    return IsolatedResult(ok=False, error_code=code, exit_code=exit_code)


# ---------------------------------------------------------------- worker side (runs in the child process)


def discard_output() -> None:
    """Point stdout and stderr (Python objects and raw descriptors) at the null device: worker output may hold text."""
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    os.dup2(null, 2)
    sys.stdout = sys.stderr = open(os.devnull, "w")  # noqa: SIM115 - lives as long as the process


def resolve_target(target: str) -> Any:
    """Import `package.module:function`. Heavy imports therefore happen only after `go`."""
    module_name, _, function_name = target.partition(":")
    return getattr(importlib.import_module(module_name), function_name)


def run_target(target: str, args: Sequence[Any]) -> dict[str, Any]:
    """Call the target and turn its outcome into a message; exception text is never included."""
    try:
        return {"kind": "result", "value": resolve_target(target)(*args)}
    except MemoryError:
        return {"kind": "error", "code": WORKER_MEMORY_EXCEEDED}
    except Exception:
        return {"kind": "error", "code": WORKER_CRASHED}


def encode_message(message: dict[str, Any]) -> bytes:
    """JSON-encode a message; a value JSON cannot carry becomes a protocol error instead of a crash."""
    try:
        return json.dumps(message).encode("utf-8")
    except (TypeError, ValueError):
        return json.dumps({"kind": "error", "code": WORKER_PROTOCOL_ERROR}).encode("utf-8")


def worker_entry(conn: PipeEnd, target: str, args: Sequence[Any]) -> None:
    """Child process entry: stay silent, wait for `go`, run the target, send exactly one message."""
    discard_output()
    if conn.recv_bytes(len(GO)) != GO:
        return
    conn.send_bytes(encode_message(run_target(target, args)))


# ---------------------------------------------------------------- supervisor side


@contextlib.contextmanager
def scrubbed_environment(extra: Mapping[str, str]) -> Iterator[None]:
    """Temporarily replace `os.environ` with the allowlist plus `extra`, so a spawned child inherits only that.

    Trade-off: for the few milliseconds of process creation other threads see the reduced environment; settings are
    read once at startup, so nothing in this application reads the environment at that moment.
    """
    with ENV_LOCK:
        saved = dict(os.environ)
        os.environ.clear()
        os.environ.update({name: value for name, value in saved.items() if name.upper() in WORKER_ENV_ALLOWLIST})
        os.environ.update(extra)
        try:
            yield
        finally:
            os.environ.clear()
            os.environ.update(saved)


def start_worker(target: str, args: Sequence[Any], extra_env: Mapping[str, str], job: int | None) -> WorkerHandle:
    """Spawn the worker. It does nothing yet: it blocks until `send_go`."""
    context = mp.get_context("spawn")
    parent_conn, child_conn = context.Pipe(duplex=True)
    process = context.Process(target=worker_entry, args=(child_conn, target, tuple(args)), daemon=True)
    with scrubbed_environment(extra_env):
        process.start()
    child_conn.close()
    return WorkerHandle(process=process, conn=parent_conn, job=job)


def assign_to_job(handle: WorkerHandle) -> None:
    """Put the worker into its job. Must happen before `send_go`."""
    if handle.job is None:
        raise IsolationError("no job to assign to")
    win_job.assign_pid(handle.job, handle.process.pid or 0)


def send_go(handle: WorkerHandle) -> None:
    """Release the worker: only now may it import anything or touch the document."""
    handle.conn.send_bytes(GO)


def parse_message(raw: bytes) -> IsolatedResult:
    """Validate one worker message. Anything that is not exactly a result or a known error is a protocol error."""
    try:
        message = json.loads(raw)
    except (ValueError, RecursionError):
        return failure(WORKER_PROTOCOL_ERROR)
    if not isinstance(message, dict):
        return failure(WORKER_PROTOCOL_ERROR)
    if message.get("kind") == "result":
        return IsolatedResult(ok=True, value=message.get("value"))
    if message.get("kind") == "error" and message.get("code") in WORKER_REPORTABLE_CODES:
        return failure(message["code"])
    return failure(WORKER_PROTOCOL_ERROR)


def read_message(conn: PipeEnd, max_bytes: int) -> IsolatedResult | None:
    """The worker's message if one is waiting, else None. An over-long message is a protocol error."""
    try:
        if not conn.poll(0):
            return None
        return parse_message(conn.recv_bytes(max_bytes))
    except (EOFError, BrokenPipeError):
        return None  # pipe ended with nothing in it: decided by the process sentinel, never by the pipe alone
    except OSError:
        return failure(WORKER_PROTOCOL_ERROR)


def worker_exit_code(process: BaseProcess) -> int | None:
    """Exit code of a worker that has ended (None if it somehow has not)."""
    process.join(JOIN_TIMEOUT_S)
    return process.exitcode


def wait_for_outcome(handle: WorkerHandle, deadline_s: float, max_message_bytes: int) -> IsolatedResult:
    """Wait for the first of: a message, the worker dying, the deadline. Never blocks on `recv` without a timeout."""
    end = time.monotonic() + deadline_s
    while True:
        remaining = end - time.monotonic()
        if remaining <= 0:
            return failure(EXTRACTION_TIMEOUT)
        ready = connection.wait([handle.conn, handle.process.sentinel], timeout=min(POLL_INTERVAL_S, remaining))
        message = read_message(handle.conn, max_message_bytes)
        if message is not None:
            return message
        if handle.process.sentinel in ready:
            return failure(WORKER_CRASHED, worker_exit_code(handle.process))


def release(handle: WorkerHandle | None, job: int | None = None) -> None:
    """Close the job (kills the whole process tree), then make sure the worker is gone and the pipe is closed."""
    job = job if job is not None else (handle.job if handle else None)
    if job is not None:
        win_job.close_job(job)
    if handle is None:
        return
    handle.process.join(JOIN_TIMEOUT_S)
    if handle.process.is_alive():
        handle.process.kill()
        handle.process.join(JOIN_TIMEOUT_S)
    handle.conn.close()


def confine_worker(
    target: str, args: Sequence[Any], memory_cap_mb: int, active_process_limit: int, extra_env: Mapping[str, str]
) -> WorkerHandle:
    """Create the job, start the worker, and assign it to the job. Any failure cleans up and fails closed."""
    job: int | None = None
    handle: WorkerHandle | None = None
    try:
        job = win_job.create_job(memory_cap_mb * MB, active_process_limit)
        handle = start_worker(target, args, extra_env, job)
        assign_to_job(handle)
        return handle
    except OSError as exc:
        release(handle, job)
        raise IsolationError("worker could not be confined") from exc


def run_isolated(
    target: str,
    args: Sequence[Any] = (),
    *,
    deadline_s: float,
    memory_cap_mb: int,
    active_process_limit: int = DEFAULT_ACTIVE_PROCESS_LIMIT,
    extra_env: Mapping[str, str] | None = None,
    max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES,
) -> IsolatedResult:
    """Run `target` ("package.module:function", JSON-serialisable args and result) in a confined worker.

    Always returns a typed `IsolatedResult`; never raises for worker problems and never runs the target unconfined.
    """
    if sys.platform != "win32":  # the POSIX branch is specified (ADR-19) but untested, so it fails closed for now
        return failure(WORKER_ISOLATION_UNAVAILABLE)
    started = time.monotonic()
    handle: WorkerHandle | None = None
    try:
        handle = confine_worker(target, args, memory_cap_mb, active_process_limit, extra_env or {})
        send_go(handle)
        result = wait_for_outcome(handle, deadline_s, max_message_bytes)
    except IsolationError:
        result = failure(WORKER_ISOLATION_UNAVAILABLE)
    finally:
        release(handle)
    logger.info(
        "isolated run finished ok=%s code=%s ms=%d", result.ok, result.error_code, (time.monotonic() - started) * 1000
    )
    return result

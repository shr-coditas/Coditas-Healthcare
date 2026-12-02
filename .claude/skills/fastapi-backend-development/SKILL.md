---
name: fastapi-backend-development
description: Use when writing or changing any backend Python code in this project (FastAPI routes, services, pipeline stages, DB access, background tasks, logging). Enforces small single-purpose functions, container-friendly logging, shared helpers in a utils module, library-before-homegrown checks, and deadlock-free async.
---

# FastAPI backend development

Applies to everything under `backend/app/`. Layout and process model come from
`specs/01-scope-and-architecture.md` (§2.1, §4, ADR-03, ADR-19). If this skill and a spec disagree, the spec wins; say so and ask.

## 1. Functions: one responsibility, small

- A function does one thing, and its name says what (`save_original`, not `handle_upload`).
- Aim for at most ~20 lines. If you need a comment to separate "steps", split into functions.
- Routes in `api/` only: parse/validate request, call one service/pipeline function, return a response model. No business logic, no SQL, no file parsing.
- Typed signatures and return types (Pydantic models or dataclasses at boundaries). No `dict` soup.
- Errors: raise typed exceptions from `core/errors.py`; map them to HTTP codes in one exception handler, not in every route.

## 2. Helpers: no `_` prefix, shared ones go in utils

- Do **not** start function names with `_` by default. It adds noise and the helper is usually reusable.
- A helper used (or plausibly usable) outside one function goes in `app/core/utils.py` (or a focused `app/core/<topic>_utils.py` once utils grows), with a plain name and a docstring of one line.
- `_name` is allowed only for a function used by exactly one caller in the same file with no reuse value. Prefer inlining it.
- Before adding a helper, grep utils for an existing one.

## 3. Use a ready-made solution before writing your own

Before implementing any helper, check, in this order: standard library (`re`, `pathlib`, `hashlib`, `uuid`, `datetime`, `secrets`), then an already-installed dependency (Pydantic validators, SQLAlchemy, Presidio, PyMuPDF), then a small maintained free library.

- State the finding in one line in the PR/commit or spec note: "using `re` / `filetype`" or "homegrown because X".
- A new dependency needs justification (CLAUDE.md §12) and approval; do not add silently.
- Never hand-roll: regex engines, date parsing, MIME sniffing, retry/backoff, UUID/hash, multipart parsing, config loading (`pydantic-settings`).

## 4. Logging: stdout, structured, PHI-free

- One configuration in `app/core/logging.py`, called once at startup. Handler = `StreamHandler(sys.stdout)`, so `docker logs` shows everything. No log files, no rotation.
- Per module: `logger = logging.getLogger(__name__)`. Never `print`.
- Use lazy formatting: `logger.info("stage done run_id=%s stage=%s ms=%d", run_id, stage, ms)`.
- Log identifiers, stage names, durations, error codes, counts. **Never** log document text, filenames supplied by users, patient fields, LLM prompts/responses, or exception messages that may embed text. Log the exception *type/code* (`logger.exception` only where the traceback cannot contain PHI; otherwise log the code).
- Log at boundaries: request accepted/rejected, stage start/end, retries, failures, deadline kills. Not inside tight loops.
- Include `run_id`/`document_id` via a context variable or `extra`, not by string-building in every call.

## 5. Async correctness (no blocked loop, no deadlocks)

- `async def` only when the body awaits async I/O. Otherwise write a plain `def` route; FastAPI runs it in the thread pool.
- Never call blocking code inside `async def`: PyMuPDF, Tesseract/subprocess, sync SQLAlchemy, `requests`, `time.sleep`, large file reads. Use `await asyncio.to_thread(fn, ...)` / `run_in_threadpool`, or the isolated worker (ADR-19).
- Pick one DB style (sync session in plain `def`, or async engine everywhere) and do not mix. State the choice in the spec before M0 code.
- Every await on external I/O (DB, LLM, worker pipe) has a timeout (`asyncio.timeout` / client timeout). Never wait forever.
- No lock held across an `await` that could need the same lock. Prefer queues/DB status over shared mutable state. Avoid nested locks.
- Background tasks (the supervisor): catch and log exceptions per item so the loop survives, handle `asyncio.CancelledError` by cleaning up and re-raising, and keep a reference to the task so it is not garbage-collected.
- Create one DB session per request/unit of work via dependency injection; never share sessions across tasks/threads.
- Streaming uploads: enforce the size cap while reading chunks, not after loading the whole file.

## 6. No extra abstraction

- No repository/factory/interface/base-class layers, no plugin systems. Plain functions and Pydantic models first.
- Add an abstraction only when two real implementations exist today or a spec ADR requires it. Write the reason in the ADR.
- Config comes from one `Settings` object (`pydantic-settings`); no scattered `os.environ`.

## 7. Before you finish a change

- [ ] Spec updated first (CLAUDE.md §10) and the change maps to an acceptance criterion.
- [ ] No function over ~20 lines or doing two things; no needless `_` helpers.
- [ ] Library alternative checked and noted.
- [ ] Logs go to stdout and contain no PHI.
- [ ] No blocking call in `async def`; timeouts on awaits.
- [ ] Pytest tests pass (unit + API test with `httpx`/`TestClient`); say which ran.

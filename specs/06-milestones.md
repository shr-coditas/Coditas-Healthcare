# 06 — Implementation Milestones

Status: Draft · Spec version: v0.11 (v0.11: M2b dashboard shell specified, D17 in 09; v0.10: M2 as built, D16 in 09; v0.9: M2 detailed design, D15 in 09; v0.8: M1 steps 5-6 as built, D13 in 09; v0.7: M1 step 4 as built, D12 in 09; v0.6: M1 intake rules, codes and limits made exact, D11 in 09; v0.5: criteria aligned with the simplified schema and trace, D10 in 09). One milestone in flight at a time; each ends with your approval. Size: S ≈ small, M ≈ medium, L ≈ large.

Every milestone includes: updated specs, tests named after acceptance criteria (`test_m2_ac3_...`), a dashboard
walk-through, and a PHI/security note. Dataset (07) grows only with what the milestone needs.

```
M0 Foundations ─► M1 Upload+Validation ─► M2 Text Extraction ─► M2b Dashboard Shell ─► M3 PHI Redaction (Presidio) ─► M4 Extraction+Validation
      ─► M5 Bounded Agent ─► M5b NeMo Guardrails (primary) + comparison ─► M6 Evaluation ─► M7 Review+Audit ─► M8 Hardening+E2E+Docs
```

---

## M0 — Foundations (S–M)
**Goal:** a working skeleton where tests run, the DB migrates, logs are PHI-safe, and a first synthetic dataset exists.
**Scope:** (after your approval of 00–08) project-own git repo and `.gitignore` already created (Q17) — M0 adds a
staged-files check that fails if a non-synthetic PDF/image or `.env` is staged, and a first commit once you ask; backend skeleton, config via env, safe
logger; **Docker Compose with PostgreSQL 16** (dev + `healthcare_test` databases, ADR-26) + Alembic baseline; `GET /health`; React shell calling `/health`; environment check
script (Python, Node, Docker **daemon running**, Compose, Tesseract installed + `eng` data — each reported pass/fail with the fix; Docker daemon and Tesseract were both **missing/not running on 2026-12-03**); synthetic generator v0 (3 layouts × 2 patients, text-PDF only).
**Out:** any business feature.
**Acceptance criteria**
- M0-AC1 `pytest` runs green from a clean checkout with one documented command.
- M0-AC2 `alembic upgrade head`, `downgrade base`, `upgrade head` succeed on the test DB.
- M0-AC3 `GET /health` returns 200 with DB connectivity status; dashboard shows it.
- M0-AC4 **Canary log test:** a log call/exception carrying a canary identifier never appears in captured log output
  (safe logger drops non-allowlisted fields; exception sanitiser removes message bodies).
- M0-AC6 **Repository hygiene (Q17):** the project is its own git repository; a staged-files check fails when a `.env`
  file or a PDF/image outside `backend/tests/data/synthetic/` is staged, and passes for normal source files.
- M0-AC7 **Local database service (Q2, ADR-26):** `docker compose up -d postgres` starts `postgres:16` bound to `127.0.0.1` only, with a named volume and a passing healthcheck; credentials come from an uncommitted `.env` (a test fails if `.env` is tracked or if a password literal appears in `docker-compose.yml`); the dev and `healthcare_test` databases exist; the environment check reports a stopped Docker daemon with an actionable message rather than a stack trace; `docker compose down -v` followed by `up` restores a clean empty database.
- M0-AC5 Generator produces ≥ 6 PDFs, each with a `.truth.json` ground-truth file and a `.phi.json` list of planted PHI
  canaries; generation is deterministic (seeded).
**Tests:** unit (logger, config), integration (migrations), API (`/health`), frontend smoke (Vitest).
**Manual:** open dashboard → "Backend OK, DB OK".
**Dependencies introduced:** FastAPI, Uvicorn, SQLAlchemy, Alembic, psycopg, Pydantic, pytest(+cov), Ruff, mypy,
Faker, reportlab, Vite/React/TS/Vitest.

## M1 — Upload and Intake Validation (M)
**Goal:** safely accept files and show them in a list with status.
**Scope:** `POST /documents`, `GET /documents`, `GET /documents/{id}`; validation by **content** (magic bytes), size,
page count, pixel count, encrypted/JS/embedded-file PDF rejection, image `verify()` — all parser work runs in the
**isolated worker** (`run_isolated(fn, deadline, memory_cap)`: spawn process, Windows Job Object, tree-kill, typed
result; ADR-19), built here and reused by M2; original stored under UUID key;
`documents` + `processing_runs` (status `queued`) + `audit_log`; dashboard: upload form (drag-drop), document list with
status and rejection reasons; no filename stored (Q6); `GET /documents/{id}/original` (audited, not used by the UI —
AC6 needs it to exist); an allowlisted request-logging middleware (method, route template, status, duration — never the
query string, filename or body; carried over from M0); generated document labels only, no user-typed label (v0.6, P5).
**Out:** actually processing anything (run stays `queued`).
**Acceptance criteria**
- M1-AC1 Valid PDF/JPG/JPEG/PNG accepted → 202, document + queued run + audit row created; original exists on disk,
  SHA-256 recorded.
- M1-AC2 File with `.pdf` extension but PNG bytes is handled by **detected** type; `.exe`/`.txt`/`.docx` renamed
  to `.pdf` are rejected `unsupported_type`. A PDF must have `%PDF-` at **byte zero** (a deliberate compatibility
  restriction, see "M1 intake rules").
- M1-AC3 Rejected with the typed codes and HTTP statuses of "M1 intake rules" below, nothing persisted: > 10 MiB,
  0 bytes, > 15 pages, image over 25 MP (including a tiny file whose header claims huge dimensions), corrupt, truncated,
  repaired or structurally damaged PDF (exact detection signals below), corrupt or truncated image, multi-frame image,
  encrypted PDF, PDF with JavaScript or embedded files. The damage-detection fixtures are a regression set: the test
  fails if a PyMuPDF/Pillow upgrade stops one of its signals from firing.
- M1-AC4 Client filename never appears in DB, logs, or storage path; path-traversal filenames (`../../x.pdf`) are inert.
- M1-AC5 Duplicate SHA-256 accepted with a `duplicate_of` hint (Q12).
- M1-AC6 Original file is not reachable via any unauthenticated static route; only `GET /documents/{id}/original`, which
  writes an `original_accessed` audit row and answers `Content-Disposition: attachment` named after the generated label
  (never a client filename); the UI does not use it (v0.11: M2b-AC7 lets the document detail page fetch it, only after an explicit click; the endpoint itself is unchanged).
- M1-AC7 Dashboard lists accepted uploads with their status and no PHI; a rejected upload shows its reason code
  **on the upload form only** (no list of past rejections, no `documents` row); the rejection is recorded as an
  `audit_log` row (`document_rejected`, reason code in `detail`, no target).
- M1-AC8 **Hard timeout:** a worker function that never returns (stand-in for a hung parser) is killed at the deadline
  → typed `extraction_timeout`, no surviving process; a worker that spawns a child process leaves **no orphan child**
  after kill (the Windows leak case); a memory hog under the cap fails with `worker_memory_exceeded`; a worker crash
  gives `worker_crashed`; worker stderr/stdout never reach logs; the supervisor itself stays responsive throughout.
- M1-AC9 **Roles are separate (01 §2.1):** *(v0.6: M1 has no supervisor loop — runs stay `queued` — so "busy" is tested
  with an upload whose intake open-test hangs; the same criterion is re-run against the real supervisor in M2.)* While the
  supervisor is busy with a hung document (killed at its deadline),
  `GET /health` and `POST /documents` still answer within 1 s (FastAPI is not blocked); the API route performs no parsing
  beyond the magic-byte sniff and the isolated intake open-test; the processing worker is granted no DB/network (its scrubbed environment has no DB URL, API key or proxy; the worker package imports no DB or HTTP client — asserted by an import-graph test; a test that tries a DB connection with the real URL absent and a socket connect from inside a worker documents what is and is not enforced: **Job Objects do not block sockets**, so network denial is *not* OS-enforced, R-37); concurrency is 1 and a second upload queues.
- M1-AC10 **Job Object contract (ADR-19):** the worker does nothing before `go`; assignment to the job happens before
  `go`; a failed assignment fails closed (`worker_isolation_unavailable`) and nothing runs unconfined; the
  `ActiveProcessLimit` blocks an unexpected extra child while the one allowed OCR child still starts; the worker cannot
  break away from the job; a pipe break without a final result is classified `worker_crashed(exit_code)`, while a normal
  exit after the result is not.
### M1 intake rules (v0.6, D11 in 09) — exact behaviour behind AC2/AC3

**Limits** (configuration, not constants): `max_upload_bytes` 10 MiB · `max_pdf_pages` 15 · `max_image_pixels` 25 000 000 ·
`intake_deadline_s` 10 · `intake_memory_cap_mb` 512. At most **one** intake worker runs at a time (a lock), so parallel
uploads cannot multiply memory; a second upload waits.

**Codes and HTTP status** (body is always `{"error": "<code>"}`; nothing else is returned):
| Status | Code | When |
|--------|------|------|
| 413 | `file_too_large` | the upload exceeds `max_upload_bytes` (counted while streaming; reading stops at the limit) |
| 415 | `unsupported_type` | detected content is not PDF/JPEG/PNG (including renamed `.exe`/`.txt`/`.docx`), a PDF without `%PDF-` at byte zero, or a multi-frame image |
| 422 | `empty_file` (also: no `file` part, or a body that is not multipart; v0.7, D12) · `too_many_pages` · `image_too_large` · `corrupt_file` · `encrypted_pdf` · `pdf_active_content` | see the rules below; `pdf_active_content` = JavaScript **or** embedded files |
| 503 | `intake_unavailable` | the isolated intake worker timed out, crashed, exceeded memory or could not be confined — the server's problem, not the file's. The audit detail carries the worker code (`extraction_timeout`, `worker_crashed`, `worker_memory_exceeded`, `worker_isolation_unavailable`) |

Every rejection (including 503) writes one `audit_log` row `document_rejected` with `{"reason": "<code>"}` and no target (503: `{"reason": "intake_unavailable", "worker_code": "<worker code>"}`; if that audit write itself fails the request fails closed with `500 internal_error`);
no `documents` row, no file, no temporary file remains.

**Type detection.** By magic bytes of the first bytes only: PDF = `%PDF-` at **byte zero**; PNG = 8-byte signature; JPEG =
`FF D8 FF`. *Deliberate compatibility restriction (P9):* some real-world PDFs carry leading whitespace or junk before
`%PDF-` and other readers open them; the MVP rejects them as `unsupported_type`. The user can re-save the file. Revisit
only if real documents hit this. The client's extension and `Content-Type` are ignored.

**PDF damage — exactly how it is detected.** Evidence: three probes on PyMuPDF 1.27.2.3 / MuPDF 1.27.2 (synthetic data,
2026-12-03). A single check such as `is_repaired` is **not enough**, so the intake open-test applies these signals in
order; the first one that fires decides the code:
1. `%PDF-` at byte zero — else `unsupported_type`.
2. `pymupdf.open(...)` raises (header-only file, garbage after the header, truncated at 60 %) — `corrupt_file`.
3. `doc.is_pdf` false — `corrupt_file`.
4. Encrypted — `encrypted_pdf`. Signal: the **trailer has an `/Encrypt` entry** (`doc.xref_get_key(-1, "Encrypt")` is not `null`), plus `needs_pass`/`is_encrypted` as a second line. *Why the trailer:* a PDF protected only by an owner password (restricted editing, opens without a password) is auto-authenticated by MuPDF, so `is_encrypted` is false and `needs_pass` is 0 for it (probe, 2026-12-03); those two flags alone would let it through. Checked *before* any page work so an encrypted file is not misreported as corrupt.
5. `doc.is_repaired` true (truncated at 30 % and 90 %, tail cut off, broken `startxref`) — `corrupt_file`.
6. `doc.page_count` < 1 (a missing `/Pages` tree opens "fine" with zero pages and `is_repaired` false) — `corrupt_file`; > `max_pdf_pages` — `too_many_pages`.
7. Active content: every indirect object is inspected (not only the catalog) for JavaScript (`/JS`, `/JavaScript`, including `/OpenAction`, `/AA` and annotation/widget actions) and for embedded files (`/EmbeddedFile(s)`, `/Filespec`, file-attachment annotations) — `pdf_active_content`.
8. For **every** page: load it, extract text words and render it at 20 dpi without alpha (corrupt *image data* gives no warning at all until the page is rendered; a corrupt *content stream* warns during text extraction) — any exception is `corrupt_file`.
9. MuPDF's warning log is cleared before step 2 and read after step 8: **any warning or error text at all is `corrupt_file`** (strict mode). This catches damage that leaves `is_repaired` false (corrupt content stream, corrupt JPEG data inside the PDF). *Trade-off:* a real-world PDF with a harmless warning will be rejected; chosen on purpose for the MVP, safe to relax later only by an explicit, evidence-based allowlist recorded here.
No signal fires — and the file is **accepted** — for trailing junk after `%%EOF` and for a cleanly re-saved file (probe: no warnings).

*What this does and does not claim.* It claims: "MuPDF reports no problem while opening, loading and rendering every page."
It does **not** claim the file is intact: damage in objects that this check never loads (for example unreferenced objects) is
invisible to it, and the warning text belongs to this MuPDF version. Hence PyMuPDF is **pinned to the 1.27.2 line** and the
fixtures above (one per signal, plus the two accepted cases) form a regression test that fails if an upgrade changes them.
M2 re-checks the text layer when it extracts text.

**Image bombs — dimension checks alone are not enough.** Layers, in order, all inside the intake worker:
1. **Header first:** open lazily (no decode), compute `width × height` as a Python integer, reject above `max_image_pixels` — `image_too_large`. This covers both a genuinely huge image and a tiny file that merely *claims* huge dimensions (probe: a 128-byte PNG claiming 50 000 × 50 000).
2. **Pillow's own guard, tightened:** set `Image.MAX_IMAGE_PIXELS` to the same limit and turn `DecompressionBombWarning` into an error. Pillow only *errors* at twice its limit and merely *warns* between 1× and 2× (probe), so without this the band 25–50 MP would slip through step 1's bookkeeping if it were ever bypassed. Warning and error both map to `image_too_large`.
3. **Multi-frame images** (animated PNG, multi-picture JPEG) — `unsupported_type`: frames are not bounded by the header check, and later stages read only the first frame, so extra frames would be content nobody looks at.
4. **`verify()` then a full decode (`load()`)**, only after steps 1–3 pass — `corrupt_file` on failure. Each alone has a gap (tested, `test_m1_ac3_each_pillow_step_catches_what_the_others_miss`): opening reads only the header, so truncation goes unnoticed; `load()` does **not** check PNG chunk checksums (a PNG with a flipped checksum decoded fine); `verify()` catches truncation and bad checksums in a PNG but does nothing for a JPEG, where `load()` is the only check. *(Correction, 2026-12-03: an earlier version of this paragraph said `verify()` misses truncated PNG data. That came from a probe that never actually called `verify()`; the step-3 test showed the opposite.)* A ≤ 25 MP image decodes to at most about 100 MB (8-bit RGBA), within the memory cap.
5. **What the pixel count does not cover, and what does:** metadata chunk bombs (compressed PNG text chunks) are stopped by Pillow's own text-chunk limits and become `corrupt_file` (probe: a 200 MB-inflating `zTXt` chunk is refused); everything is bounded by the 10 MiB upload cap; a stream that inflates past what the header declares decodes the declared size and ignores the rest (probe); a decoder that runs too long is killed at `intake_deadline_s`; native memory growth is stopped by the 512 MB cap. The last two are the backstop for anything not anticipated — proven by M1-AC8 with stand-in hung and memory-hog workers, **not** by feeding every possible decoder exploit (R-19 stays open).
*Not checked in M1:* the pixel size of a PDF page when rendered at OCR resolution — a render pixel cap is an M2 concern (M2-AC6).

**As built in step 4 (v0.7, D12 in 09).**
- *Upload receiver:* the route is `async` and feeds `request.stream()` into python-multipart's `MultipartParser` (Starlette's `UploadFile` would spool the whole body before the route runs and so cannot stop at the limit). The file part may be at most `max_upload_bytes` (exactly 10 MiB accepted, +1 byte gives 413); the raw body is also cut at the limit plus a 64 KiB multipart-framing allowance. Only the first part named `file` is used; the client filename and `Content-Type` are never read. Bytes go to `storage/tmp/upload-<random>.part`, then are moved atomically (same volume) to `storage/originals/<uuid>`.
- *Order and atomicity:* the file is moved into place first, then the `documents` + queued `processing_runs` + `audit_log` rows are inserted in one transaction; if the insert fails the file is removed and the answer is `500 internal_error`.
- *Responses:* `POST /documents` gives 202 with the document object. `GET /documents` gives `{"items": [...]}`, newest first, no pagination. Document fields: `id, label, file_type, size_bytes, page_count, created_at, status, error_code, duplicate_of` (`status` and `error_code` from the latest run; `duplicate_of` computed at read time as the earliest document with the same SHA-256, `null` for that earliest copy). `sha256` and `storage_key` are never returned. `GET /documents/{id}/original` gives an attachment named `<label>.<pdf|jpg|png>`, the detected content type, `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`. A malformed or unknown id on `{id}` routes gives `404 {"error": "not_found"}`; an original missing on disk gives `500 internal_error` and no `original_accessed` row.
- *Audit values:* `actor = local-user`, `target_type = document`; `document_uploaded` targets the document.
- *`config_snapshot`:* `{"git_sha": "<HEAD or unknown>", "limits": {the five intake limits}}` and nothing else (a unit test with canary secrets proves none leak).
- *Configuration:* new setting `storage_dir` (env `STORAGE_DIR`, default `<repo>/storage`, gitignored, outside any served path); `originals/` and `tmp/` live under it.
- *Dependency:* `python-multipart` lower bound raised to `>=0.0.34` (`max_header_size`, so a 10 000-character client filename is an ignored header and not a rejection); imported as `python_multipart`.
- *Known gap:* an unexpected exception inside the intake call returns Starlette's default 500 page, not the JSON `{"error": ...}` body (no catch-all handler yet).

**As built in steps 5–6 (v0.8, D13 in 09).**
- *Request-logging middleware (`app/core/request_log.py`):* a pure ASGI middleware (not `BaseHTTPMiddleware`, so `request.stream()` in the upload receiver is unaffected), registered outermost in `app/main.py`. One JSON line per HTTP request, logger `app.core.request_log`: `msg "request handled"`, `route`, `method`, `status_code`, `duration_ms` and nothing else (never query string, filename, headers, body, client address or the concrete id). `route` is the matched route **template as FastAPI names it**, e.g. `/documents/{document_id}` and `/documents/{document_id}/original` (the `{id}` used in this spec's prose is shorthand); unmatched URLs log the fixed value `unmatched`. An escaping exception is logged as 500 and re-raised.
- *Safe logger changes (`app/core/logging.py`, `app/core/errors.py`):* per-field sanitisers so the safe logger keeps `method` (`^[A-Z]{3,7}$`) and `route` (`^[a-z0-9_.:/{}-]{1,64}$`) and redacts anything else in those fields; `path` is **removed** from the allowed extra fields so a raw path cannot be logged by mistake; the existing "request failed" warning now logs `route` instead of the raw path (it used to include the concrete document id). `uvicorn.access` is **disabled** (its line carries the client address, raw path and query string and was already reduced to placeholders by the safe logger); the middleware is the single per-request line. An error response therefore yields two lines: the request line and the "request failed" warning.
- *Dashboard (AC7, `frontend/src`):* `UploadForm` (native HTML5 drag-and-drop plus a "Choose file" button, one file at a time; shows only the latest outcome, so there is no rejection history; the client filename goes only into the multipart body and is never rendered, stored or logged) and `DocumentList` (label, type, pages, size, `queued` badge, uploaded time, "duplicate of doc-xxxxxx" badge resolved from the list; loading, error with retry and empty states; no filename, no link to the original; no polling). Typed client in `src/api/documents.ts`; readable message per rejection code in `src/uploadMessages.ts`, shown with the code itself. Network failure and a non-JSON 500 get generic messages. No new npm dependency.
- *Flaky AC10 test, diagnosed and fixed (2026-12-03):* `test_m1_ac10_process_limit_blocks_an_extra_child_but_allows_the_allowed_ones` failed in most runs because its stand-in child was started with `sys.executable`, which inside a virtual environment on Windows is a launcher stub that starts the real interpreter as a second process; each "child" therefore used two slots of the job's process limit and the outcome depended on a race between the stub and its child (30 repeated runs: 28 gave a different result than the test expects). The stand-in now uses the real interpreter (`sys._base_executable`), a single process like the one OCR child (`tesseract.exe`) the limit of 3 is sized for. After the fix: 30 of 30 repeated scenario runs and 15 of 15 runs of the test alone gave the expected result, and the isolation suite and the full suite passed. **No product code changed**: the Job Object limit itself was never wrong. M2 note: the OCR child must be one process (`tesseract.exe` is); if a future child is started through a Python launcher it will count twice.
- *Known limit still open:* the unhandled-exception 500 from the intake call is still not JSON.

**Tests:** unit (each validator, with generated malformed fixtures), API (upload matrix incl. negative cases),
integration (DB + filesystem atomicity: failed DB insert leaves no orphan file), canary (filename/metadata
canaries absent from DB/logs), frontend (upload component). Detailed list: `docs/test-plans/m1.md`.
**Manual:** upload good PDF, renamed .txt, oversized file, encrypted PDF; confirm UI messages.
**Dependencies:** PyMuPDF (pinned `>=1.27.2,<1.28`), Pillow, python-multipart; `psutil` in dev/test only (orphan-process
checks). *PyMuPDF 2.x was rejected:* it adds numpy, onnxruntime, networkx, pymupdf-layout, pymupdf4llm and others as hard
requirements, none of which this project needs.

## M2 — Local Text Extraction (M–L)
**Goal:** turn accepted files into structured text with layout and OCR quality **inside the worker** — raw text never leaves it and is never persisted.
**Scope:** the supervisor picks up queued runs and starts the processing worker (ADR-19); the worker runs the extraction functions and, **until M3 adds redaction, returns metadata only** (page count, method per page, line/word counts, OCR mean + per-line quality, timings) — never text; the text-level checks (AC1, AC3) call the extraction functions directly in tests on synthetic documents; PDF text-layer extraction with line reconstruction from word boxes; per-page
fallback to OCR when text is sparse (threshold config) or document is an image; OCR via Tesseract (the only engine, ADR-22, one `ocr_page()` function) with word
confidence kept as per-line OCR quality (ADR-23); page rendering at bounded DPI; per-document timeout; `agent_events` stage events (one `stage` row per stage, seq reserved at start — 08 §2)
with durations; run status/stage updated; dashboard shows run stage, page count, method per page, OCR
mean confidence (no text shown).
**Out:** redaction, LLM.
**M2 detailed design (v0.9, D15 in 09) — the contract the worker, supervisor, API and dashboard are built against**
- *Supervisor (`app/pipeline/supervisor.py`):* a daemon thread started in the FastAPI lifespan (not at import), stopped cleanly on shutdown; concurrency 1. Each tick it claims the oldest `queued` run with `SELECT … FOR UPDATE SKIP LOCKED`, sets `status=running`, `current_stage=text_extraction`, `started_at`, then calls `run_isolated("app.worker.extract:extract_document", (storage path, file_type, limits), deadline_s=extraction_deadline_s, memory_cap_mb=extraction_memory_cap_mb, extra_env={"OMP_THREAD_LIMIT": "1", "TESSERACT_CMD": …})`. The supervisor opens no document and parses no text. It validates the worker's answer with a Pydantic model (`extra=forbid`); anything that does not validate is `failed(worker_protocol_error)`. Success: store `extraction_summary`, record the Tesseract version in `config_snapshot`, `status=completed`, `current_stage=done`, `finished_at`. Failure: `status=failed`, `error_code` from the closed set `extraction_timeout | worker_crashed | worker_memory_exceeded | worker_isolation_unavailable | worker_protocol_error | ocr_unavailable | extraction_failed`, `finished_at`. A supervisor error must never kill the thread: log the error type only, mark the run `failed(extraction_failed)` and carry on. Runs left `running` after a crash are swept in M8 (not M2).
- *Worker (`app/worker/extract.py`, function `extract_document`):* imports no DB or HTTP code (the M1 import-graph test must keep passing). Returns **metadata only** as one JSON-able dict: `{"ok": true, "page_count", "pages": [{page_no, text_source, ocr_confidence, line_count, word_count, rotation_corrected, warnings, duration_ms}], "warnings": [code], "ocr": {"engine": "tesseract", "version": "<x>"} | null}` or `{"ok": false, "code": "ocr_unavailable" | "extraction_failed"}`. There is no field for text. Page warning codes: `blank_page`, `low_resolution`, `rotation_corrected`, `rotation_uncertain`, `ocr_fallback` (sparse text layer, page OCRed instead); document warning codes are the same set plus `no_text_found`. The extraction functions (`extract_text_layer`, `reconstruct_lines`, `render_page`, `ocr_page`, `detect_rotation`) take and return text for the **direct-call tests** (AC1, AC3, AC5) but `extract_document` strips it before returning.
- *Settings (defaults are "initial" until M2-AC10, all configurable):* `extraction_deadline_s=120` (v0.10: raised from the initial 60 after the M2-AC10 measurements, D16), `extraction_memory_cap_mb=1024`, `ocr_page_timeout_s=20`, `render_dpi=300` (bounded), `max_render_pixels=25_000_000` per rendered page, `sparse_text_min_chars=30` (a PDF page with fewer extracted characters is OCRed), `tesseract_cmd` (env `TESSERACT_CMD`, empty = PATH). `pytesseract` is the only new runtime dependency.
- *Trace:* one `stage` event `text_extraction` per run (outcome `ok` or `error` with the `error_code`, `duration_ms`), seq reserved when the stage starts (08 §2). Migration `0003` creates `agent_events` (03) and adds `processing_runs.extraction_summary`; models and the Pydantic event models (`extra=forbid`) are added.
- *API (01 already lists these routes):* `GET /runs/{id}` returns `{id, document_id, status, current_stage, error_code, started_at, finished_at, extraction_summary}`; `GET /runs/{id}/events` returns the flat list ordered by `seq` (no PHI by construction); the document object gains `run_id` (latest run) and `current_stage`. Unknown or malformed run id → `404 {"error": "not_found"}`. Still no text anywhere in any response.
- *Dashboard:* the document list polls every 2 s while any run is `queued` or `running` (and stops otherwise); each row shows the stage; an expandable detail shows page count, method per page, OCR mean confidence, warnings and the failure code. **No text is shown.** Built as separate components so a later restyle is cheap.
- *OCR availability (AC11):* checked when a page needs OCR, not at startup. `tools/env_check.py` already reports it.
**Acceptance criteria**
- M2-AC1 Text-layer PDF → text + lines with page numbers; extraction method `pdf_text`.
- M2-AC2 Scanned PDF and JPG/PNG → `ocr` method; per-page mean confidence recorded.
- M2-AC3 Layout reconstruction keeps a result row ("Hemoglobin  13.2  g/dL  12.0-15.5  ") on **one** line for all 3
  synthetic layouts (measured: ≥ 95 % of ground-truth rows reconstructable as a single line on clean docs).
- M2-AC4 Mixed document (some pages text, some scanned) handled per page.
- M2-AC5 Blank page, rotated page (90/180°) and very low-resolution image handled without crash: warnings recorded,
  rotation auto-corrected or flagged.
- M2-AC6 Timeout/oversized-work guard: pathological input (PDF with pathological content stream, huge-dimension image,
  OCR given a large noisy page) terminates **by process kill** within deadline + 2 s with `failed(extraction_timeout)`;
  the per-page OCR timeout (`pytesseract timeout`) fires before the document deadline on a slow page; no `tesseract`
  or worker process remains afterwards (verified by process listing in the test). Defaults tuned and recorded.
- M2-AC7 **No raw text persisted** (DB scan test finds none of the planted canaries) and logs contain none.
- M2-AC8 Run lifecycle visible: `queued → running(text_extraction) → …`, events recorded with durations.
- M2-AC9 **Trace foundation (08):** typed event models (`extra=forbid`), stage seq reservation, gapless `seq` on
  completed runs, `parent_seq` tree, readable `error_code` on failures; OBS-AC1, AC2, AC3, AC7, AC8 pass for the stage events.
- M2-AC10 **Limits validated with real workloads (Q9, ADR-19):** the initial defaults (10 MB / 15 pages / 25 MP / 60 s per document / 20 s per OCR page / 1 GB job memory) are measured on a representative synthetic set (small and large text PDFs, a 15-page PDF, scanned pages at 150/300/600 DPI, noisy/rotated/low-resolution images); a report in `docs/experiments/limits-validation.md` gives time and peak memory per class; each default is kept or changed **with the measurement**, and the spec updated. The numbers are labelled "initial" until this report exists.
- M2-AC11 **Tesseract install is checked, not assumed:** a missing/unusable Tesseract (`TESSERACT_CMD` wrong, no `eng` data) fails the run with a typed `ocr_unavailable` code and the environment check says how to fix it; the installed version is recorded in `config_snapshot`.
**Tests:** unit (line reconstruction, OCR wrapper with stub engine), integration (real Tesseract on small fixtures,
marked `ocr`), negative (blank/rotated/bomb/timeouts), canary DB/log scans, dashboard manual.
**Manual:** upload text PDF and a scanned photo; watch stages advance; compare page counts/confidence.
**Dependencies:** Tesseract (system; **installed 2026-12-03**: 5.4.0 with `eng` and `osd`, per-user folder, path in `.env` as `TESSERACT_CMD`), pytesseract. **[Q3 decided]**

**As built (v0.10, D16 in 09).**
- *Delivered as designed above:* worker `app/worker/{extract,layout,pages,ocr}.py`; supervisor `app/pipeline/supervisor.py` (+ `extraction_result.py`, `trace.py`, `app/db/runs.py`); migration `0003_m2_extraction_trace` (`agent_events` + `processing_runs.extraction_summary`); `GET /runs/{id}` and `/runs/{id}/events`; document object with `run_id` and `current_stage`; dashboard status badge, 2 s polling only while a run is active, expandable run detail.
- *Automated evidence (run by me 2026-12-03):* backend **695 passed** (6 min 50 s), ruff, ruff format and mypy strict clean; frontend **132 passed**, eslint clean, `npm run build` ok. Real Tesseract tests are marked `ocr` and skip cleanly if Tesseract is missing. M2 test files: `tests/unit/extraction/`, `tests/integration/test_m2_*` (including the QA files `test_m2_qa_*`), `tests/api/test_m2_runs_api.py`.
- *Measured:* AC3 line reconstruction on the text layer of the 3 synthetic layouts **48/48** rows on one line (target 95 %); on real OCR of 300 dpi scans **24/24** rows have the test name and a value on one line (exact-text match is lower: OCR reads "g/dL" as "g/d" at some resolutions). Mean OCR confidence 90 to 94 on the synthetic pages. Limits (AC10): see `docs/experiments/limits-validation.md`: 15-page text PDF 0.4 s; 15-page scan 150/200/300 dpi 29.5/32.7/43.8 s; mildly noisy 15-page scan 64 to 75 s (**fails the 60 s deadline with `extraction_timeout`**); peak worker memory 333 MB (451 MB at 600 dpi, 422 MB on a 23 MP image); 1 GB cap kept.
- *AC6 real worker:* a 1 s page timeout on a 300 dpi scan fails the run in under 15 s; a 4 s document deadline gives `extraction_timeout` within deadline + 2 s; a 23 MP image under a 200 MB cap gives `worker_memory_exceeded`; no `tesseract` or worker process remains in any case.
- *AC7 real worker:* canaries printed in a text PDF, a scanned PDF and a PNG were read by the real extraction, and none appears in any table (`row_to_json` over every table), any log, any API response or the storage folder.
- *AC11:* a bad `TESSERACT_CMD` fails scanned and image documents with `ocr_unavailable` while text-only PDFs and blank pages still complete; with Tesseract available its version is recorded in `config_snapshot.versions.tesseract` and `extraction_summary.ocr.version`.
- *Choices made where this spec was silent (please review, D16):* an OCR page timeout fails the whole document as `extraction_failed` (no distinct code); "very low resolution" = under 100 effective dpi (warning `low_resolution`, OCR still runs); `render_dpi` is a ceiling (a scan is not rendered above its own resolution, floor 100 dpi); `ocr_page_timeout_s` applies to each Tesseract call (orientation and OCR separately); `GET /runs/{id}/events` returns a bare JSON array; `config_snapshot` gains `extraction_limits`, `trace_schema_version` and `versions.tesseract`; a blank page is detected from pixels before any Tesseract call; stage log lines carry the outcome in the message text because the safe logger's field list (`core/logging.py`) has no `seq`, `event_type`, `name` or `outcome` keys.
- *Decided by you (2026-12-03):* `extraction_deadline_s` **raised from 60 s to 120 s** (you first kept 60 s, then asked for 120 s because allowed 15-page scans would otherwise fail). Measurement behind it: a clean 15-page scan takes about 44 s, a mildly noisy one 64 to 75 s (fails at 60 s with `extraction_timeout`), about 105 s under full CPU load; the per-page timeout stays 20 s. Changed in `app/core/config.py` and in the one test that asserts the default; the full suite has **not** been re-run since this change (you asked not to test now). The report `docs/experiments/limits-validation.md` keeps the numbers.
- *Known limits and findings:* the synthetic `two_column` layout is really a row-aligned table, so AC3 does not exercise flowing two-column prose; while Tesseract runs, its temporary files in the worker's TEMP folder briefly hold OCR text (`tess_*.tsv`) and are deleted after each call (M3 should give the worker a private, wiped TEMP); runs left `running` by a crash are swept in M8; one OCR row-count test (`test_m2_ac2_ocr_result_rows_stay_on_single_lines`) read 21/24 once while other work was using the CPU and could not be reproduced (24/24 in 5 idle runs and 6 runs under full CPU load, byte-identical OCR output); if it recurs, check whether `layout.py` changed mid-run.
- *Still open:* your manual dashboard walk-through (`docs/manual-tests/m2.md`); no real-browser check was done by me.

## M2b — Dashboard Shell and Document Detail (S–M) — specified v0.11 (D17), **built; awaiting your manual walk-through**
**Goal:** replace the single-page dashboard with an app shell (sidebar, top bar, routes) and a document detail page, following the user's reference mock-up (2026-12-03), with visible room for the later modules. **Frontend only: no backend, schema or migration change.**
**Scope**
- *Shell:* left sidebar with the project name and a small inline-SVG logo; top bar with breadcrumb and a system-status pill; the notice "Learning project · synthetic documents only · not HIPAA compliant" stays visible on every page (sidebar footer). Light theme, plain CSS design tokens (custom properties in `index.css`: colours, spacing, radius, type scale) taken from the mock-up: purple primary, teal for success, amber for warnings, red for failures. No UI kit, no icon library, no chart library: icons and the confidence ring are inline SVG in one `icons.tsx`.
- *Sidebar (option A):* links **Overview** and **Documents**; below a "Coming later" divider six **disabled** items, each with a "Coming in Mx" tag: Redaction (M3), Extraction (M4), Agent trace (M5), Evaluation (M6), Review (M7), History and audit (M7). A disabled item is not a link (`aria-disabled="true"`, not focusable, no route). When a milestone ships it turns into a real link; nothing else changes. No Settings page (nothing to configure yet).
- *Routes (new dependency `react-router` v7, `BrowserRouter`; chosen over a hand-written router for real URLs, back button, deep links and later milestones' routes):* `/` Overview, `/documents` list, `/documents/:id` detail, anything else a not-found page. Vite's dev server already falls back to `index.html`; production hosting is out of scope (M8).
- *Overview (`/`):* the existing upload form (behaviour unchanged), counts by run status computed in the browser from `GET /documents` (total, in progress = queued + running, completed, failed), and the 5 newest documents.
- *Documents (`/documents`):* the existing table (label, type, pages, size, status badge, uploaded, duplicate badge). The label links to the detail page. The inline "Show run details" expansion of M2 is **replaced** by the detail page (same data, same polling rule).
- *Document detail (`/documents/:id`), per the mock-up:* header (document icon, generated label, status pill, "JPEG · 1 page · 31.5 KiB", uploaded time); three stat cards; Document Preview; Processing Information; Warnings (with a count chip); Processing Timeline; Pages table with per-page warning chips.
  - *OCR confidence card:* a ring with the **unweighted mean of `ocr_confidence` over pages with `text_source = ocr`**, one decimal; caption High (≥ 85), Medium (70 to < 85), Low (< 70) "confidence in text recognition". No OCR page (text PDF) shows "-" and "OCR not used"; a run without a summary shows "-". The thresholds are the builder's choice (see D17).
  - *Processing time card:* `finished_at - started_at` of the run, formatted with the existing duration formatter; "-" while the run is queued or running.
  - *Pages processed card:* `extraction_summary.page_count`, "-" before the summary exists.
  - *Timeline:* one row per `agent_events` row (label, outcome icon, duration) plus a final "Processing finished" (completed) or "Processing failed" (failed, with the error code and its plain-English message) row that appears only when the run is terminal. A queued or running run shows the current stage as "In progress".
  - *Processing Information:* status, stage, page count, OCR engine (as in M2's `RunDetail`).
  - *Live updates:* the page reloads the document and run every 2 s only while the run is queued or running (same rule and hook as M2) and stops when it is terminal.
- *Document Preview (the only new access to an original):* the card starts as a placeholder with a **"Show original" button**; nothing is fetched on page load. On click the page calls the existing audited `GET /documents/{id}/original` with `fetch`, turns the bytes into a `Blob` and shows it from an object URL: `<img>` for JPEG/PNG, an `<iframe>` (browser PDF viewer) for PDF, chosen by the **response's** `Content-Type`. One click is one request and therefore **one `original_accessed` audit row**. The object URL is revoked when the page is left or the document changes. The backend is untouched (so `Content-Disposition: attachment`, `no-store` and `nosniff` stay as M1-AC6 defines; the blob never touches the HTTP cache). The "Processed" tab is disabled with "Coming in M3" (redacted text). Reason for click-to-load (deviates from the mock-up, which shows it at once): an original contains PHI, every view is audited, so viewing must be a deliberate act and a page reload or a polling refresh must never write an audit row.
- *Accessibility basics:* landmarks (`nav` with a label, `main`), `aria-current="page"` on the active link, visible focus, every control reachable by keyboard, statuses carried by text and icon (never colour alone), polling updates do not steal focus, contrast at least 4.5:1 for text (checked by hand, no new tooling). Supported width: 1024 px and up; below 900 px the sidebar stacks above the content (usable, not polished).
**Out:** any backend change; a Settings page; dark theme; redacted-text viewer and "blocked" banner (M3); extracted-data views (M4); trace view (M5); review and history (M7); authentication; a Download button for the original (the audited endpoint stays reachable by URL as in M1); production static hosting (M8); the storage decision (parked item 2).
**Acceptance criteria**
- M2b-AC1 **Shell:** every page shows the sidebar (project name, Overview and Documents links, the six disabled "Coming in Mx" items), the top bar with breadcrumb and status pill, and the synthetic-data/not-HIPAA notice. A disabled item is not focusable, has `aria-disabled="true"`, and clicking it changes nothing. The active link has `aria-current="page"`.
- M2b-AC2 **Status pill (keeps M0-AC3):** healthy backend and database show "System operational"; an unreachable backend shows "Backend unreachable"; a reachable backend with the database down shows "Database unavailable"; while loading it shows "Checking…". Each state also exposes the old wording ("Backend OK", "DB OK" or "DB unavailable") as accessible text.
- M2b-AC3 **Routing:** `/`, `/documents`, `/documents/:id` render their pages; an unknown path and an unknown or malformed document id (the API answers 404 for both) render a not-found page with a link back to Documents (never a blank page or an uncaught error); a deep link and a browser reload land on the same page; the document title reads "<page> · Healthcare Document Intelligence".
- M2b-AC4 **Overview:** the upload form behaves exactly as before (all M1-AC7 outcomes, one file at a time, rejection shown on the form only); counts equal the number of documents per status (including zero documents); the 5 newest documents are listed newest first; after a successful upload the counts and list refresh; the page polls only while some run is queued or running.
- M2b-AC5 **Documents list:** shows every accepted document with label, type, pages, size, status badge, uploaded time and duplicate badge; each label links to `/documents/<id>`; no filename and no link to the original anywhere in the list; empty list shows "No documents yet"; list error shows a message and Retry.
- M2b-AC6 **Detail data:** for a completed OCR document the page shows the header, the three cards, Processing Information, Pages table and Timeline from the run data with the formulas above (checked with fixtures: a single OCR page, several pages of mixed text/OCR, a text PDF with no OCR page, rounding, and no NaN or `undefined` text for any missing field); warnings appear with their labels and explanations and the count chip; a failed run shows the error code and message, "-" in the confidence and pages cards and a "Processing failed" timeline row; a queued or running run shows "In progress" and "-" and updates itself every 2 s until it is terminal, after which no further requests are made.
- M2b-AC7 **Preview:** opening the detail page makes **no** request to `/original`; clicking "Show original" makes exactly one; a PDF response renders an `iframe` and an image response an `img` (chosen by response content type, never by anything in the URL or label); the object URL is revoked on navigation away and on document change; a failed fetch (404, 500 when the file is missing on disk, network) shows a message and a retry button and writes no partial preview; "Processed" is disabled with "Coming in M3". Live check (manual, with the real backend): N clicks produce N `original_accessed` rows in `audit_log` and the response headers are unchanged from M1-AC6.
- M2b-AC8 **No leakage:** the UI renders only the fields it names. A test feeds the API fixtures extra fields carrying a canary (e.g. a `filename`, `text` or `patient_name` key) and the canary never appears in the DOM; no page shows any extracted text; nothing writes the original, a filename or a blob URL to `localStorage`, `sessionStorage`, the console or the URL.
- M2b-AC9 **Regression and gates:** every behaviour tested by the existing dashboard tests (M0-AC3, M1-AC7, M2-AC8 dashboard parts) still has a passing test after the move (tests are moved and adapted, never deleted without a replacement of the same behaviour); `npm test`, `eslint`, `tsc -b` and `npm run build` pass; the backend suite is unchanged and still passes (no backend file is modified: `git diff --stat backend/` is empty for this milestone).
**Design notes (decided now, change only with approval)**
- *Components:* `layout/AppShell` (sidebar, top bar, notice), `layout/Sidebar` (data-driven list of items: `{label, to?, milestone?}`), `layout/StatusPill` (replaces `HealthStatus`), `pages/OverviewPage`, `pages/DocumentsPage`, `pages/DocumentDetailPage`, `components/detail/*` (`DetailHeader`, `StatCards`, `ConfidenceRing`, `PreviewCard`, `InfoCard`, `WarningsCard`, `Timeline`, `PagesCard`), `icons.tsx`. Existing `UploadForm`, `StatusBadge`, `PageTable`, `usePolling`, `runMessages` and the API modules are reused as they are. `RunDetail` and the expandable row in `DocumentList` are removed once the detail page covers them.
- *Data:* `GET /documents` (list), `GET /documents/{id}` (detail header), `GET /runs/{id}` and `/runs/{id}/events` (already exist), `GET /documents/{id}/original` (preview). The OCR ring and counts are computed in the browser; no new endpoint.
- *Testing:* Vitest and React Testing Library, `MemoryRouter` for routes, `fetch` mocked per test; no browser automation in this milestone.
- *Dependencies introduced:* `react-router` (routing only). Nothing else.
**PHI/security note:** the preview displays the original document (PHI on a real document; this project uses synthetic data only). It is behind the same audited endpoint, loaded only on an explicit click, never cached (`no-store`, Blob not persisted), never written to storage or logs; the page title, breadcrumbs and URLs carry only the generated label and the document id. Whether a browser PDF viewer should ever be allowed on untrusted PDFs in a real deployment is a question for M8; M1 already rejects embedded files and malformed PDFs, and this project uses synthetic data.
**Manual:** `docs/manual-tests/m2b.md`: start backend and dashboard; Overview counts and upload; sidebar and disabled items; open a document; compare with the mock-up; Show original for a PDF and a PNG; check `audit_log` rows; unknown URL; stop the backend and see the status pill; keyboard-only pass.
**As built (2026-12-03, no spec change; version stays v0.11):**
- *Delivered:* everything in Scope and M2b-AC1 to AC9; no backend, schema or migration file changed (`git diff --stat -- backend` empty). New dependency: `react-router` ^7 only.
- *Automated evidence (run by me):* frontend 226 tests passed in 18 files (was 132), `eslint .` clean, `tsc -b` and `npm run build` clean. The backend suite was not re-run because no backend file changed. Tests were moved, not dropped: `HealthStatus` → `StatusPill`, `RunDetail` and the expandable row → detail page tests, `App` wiring → Overview tests, `DocumentList` tests adapted to the hook-plus-table split. The only behaviour removed is the inline "Show run details" row, as specified.
- *Seen in a real browser (Chrome, one window about 1280x585, running dev servers, existing JPEG document):* shell and sidebar, Documents list, detail page (all cards), Overview counts, the preview loading the original image. Database check: opening or reloading the detail page wrote **0** `original_accessed` rows; each "Show original" click wrote **exactly 1**.
- *Not verified by me:* a PDF in the preview iframe (the dev database had only a JPEG), the live queued → running → completed updates in a browser, an upload through the new Overview, a failed run's page, the status pill in its red states, keyboard-only use, other browsers and window sizes. These are in `docs/manual-tests/m2b.md`; the polling, failure, pill and keyboard behaviours are covered by unit tests only.
- *Choices made while building (not stated in the spec):* the stage and "Processing finished" rows are both derived from the run (events plus `started_at`/`finished_at`); the Pages table scrolls inside its card instead of widening the page; the preview card places the audit explanation before the button; extra internal modules `runStats.ts`, `hooks/useDocumentList.ts`, `hooks/useDocumentDetail.ts`, `hooks/usePageTitle.ts`, `layout/shellContext.ts`, `components/detail/timelineRows.ts`, `testing/*` (test helpers); sidebar links are `NavLink`s (react-router adds `aria-current="page"`); a malformed percent-encoded URL such as `/documents/%E0%A4%A` makes react-router print a console warning but the page still shows "Document not found".
- *Known limits:* the pill's text for an HTTP error from `/health` is "Backend unreachable"; with many OCR pages or a narrow window the Pages table scrolls sideways; the browser's PDF viewer may issue its own requests inside the iframe (not seen with an image; to be checked with a PDF in the manual test: it should still be one `original_accessed` row per click because the page fetches once and the viewer reads the in-memory blob).

## Decision gate after M2 — parked requirements (raised 2026-12-03, **item 1 now specified as M2b, item 2 not approved and not specified**)
**Item 1 was approved on 2026-12-03 (user: "option A, write the spec") and is specified as M2b above (v0.11, D17).** Do **not** start M3 until M2b is done and item 2 (storage) has been discussed with the user ("first do the ui, then will think about the storage"); item 2 has no requirement, acceptance criterion or schema yet. The user parked them on purpose so M2 is built first. **Claude: at the end of M2, before any M3 work, remind the user of this gate and ask whether to discuss it now.**
1. **Dashboard shell / UI polish (now M2b; the original proposal follows, history).** The user finds the dashboard not polished and wants room for the future modules. Proposal to discuss (not approved): a small milestone with a sidebar (Documents, Redaction, Extraction and Review, Agent trace, History and Audit, Evaluation, System status), future sections shown disabled with a "Coming in Mx" tag, plain CSS design tokens, `react-router` as the only new dependency. Open question: what "polished" means (clean sidebar and table, or a dense operations console showing run stages and traces).
2. **Storage and cloud free tiers.** Local filesystem (`storage/originals/<uuid>`, `STORAGE_DIR`) stays the default until decided. The user is concerned about "memory consumption" (open: disk or RAM) and wants the trade-offs of cloud free tiers for learning. Findings from 2026-12-03 (recheck before deciding, terms change): Cloudflare R2 10 GB with no egress fees; Backblaze B2 10 GB with free egress up to 3× stored data; Supabase Storage 1 GB, 50 MB per file, free projects pause when inactive; AWS gives credits for 6–12 months, not a permanent free tier; Google Cloud Storage not verified; no free tier clearly offers a BAA. Concerns: originals leave the machine (synthetic data only), a new dependency (`boto3`) and secrets in `.env`, harder upload atomicity (orphaned objects), and the isolated worker has no network so a cloud original would be downloaded to a local temp file first. Recommendation to discuss (not approved): keep local as default, run a time-boxed storage spike after M2 (R2 or B2, or local MinIO first, synthetic data only), add a retention/delete policy in M8. Needs an ADR-06 revision and the user's approval before any code.
**M2 constraints that keep this cheap:** M2 reads originals only through `settings.originals_dir` and `documents.storage_key` (no new path logic), and adds its dashboard parts as separate components, so a later storage or restyle change stays small.

## M3 — PHI Detection and Redaction (L) — the most important milestone
**Goal:** an independently testable redactor that runs **inside the worker**, and a supervisor-side verification that is the only way to obtain a `RedactedDocument` — fail-closed end to end (ADR-19, ADR-25).
**Scope:** **Presidio-based** detection per ADR-04 — built-in recognizers + NER, custom recognizers (MRN, accession,
label-anchored), per-document name propagation, allow-list; irreversible placeholder replacement (`[NAME]`, `[DATE]`…)
returning redacted pages in the worker's typed result; residual-PHI scan (Presidio re-run) in the worker; **supervisor verification (ADR-25) constructs the `RedactedDocument`**; **header-date extractor that runs before
redaction and returns value + source metadata together** (Q4, Q20), which the redactor converts into redacted-only
evidence (05 §2.1); persist one `redactions` row per run (redacted pages as jsonb; no
values, no offsets, no scores — 03, ADR-27) only after verification passes; `blocked` status on gate failure; dashboard: redaction summary (placeholder counts per category, computed from the text), redacted
text viewer, "blocked" banner. Starts with a short spike: Presidio + `en_core_web_sm` on 3 synthetic docs, run inside the worker under the real limits, to validate install, load time, memory and baseline recall before building the rest; `en_core_web_lg` is benchmarked against it (M3-AC10).
**Out:** transformer NER, visual redaction (M8), LLM. **Not allowed:** a standalone regex detector outside Presidio.
**Acceptance criteria**
- M3-AC1 **Recall:** 100 % of planted PHI canaries (all categories in the dataset, incl. OCR'd variants where text
  survived OCR) are absent from redacted text. Misses are listed individually in the test report.
- M3-AC2 **Precision:** a corpus of lab test names, numbers, units, ranges (incl. phone/ZIP/date-lookalikes such as
  `10.5`, `150-400`, `140/90`) is left intact; over-redaction rate reported; no result-row value/unit redacted.
- M3-AC3 Known-name propagation: a name found in a labelled field is redacted in headers/footers/free text on every
  page, including case variants and `Last, First` ordering.
- M3-AC4 Irreversibility: no mapping/hash/original value stored anywhere (DB schema test + canary scan of DB, logs,
  traces, API responses).
- M3-AC5 Gate: injecting a canary into the redacted output makes the worker's residual scan fail → run `blocked(phi_gate_blocked)`
  and **no LLM call is possible** (the LLM client rejects anything but a verified `RedactedDocument`; a test passes a raw
  extracted-text object and an unverified worker message and expects `TypeError`/guard error).
- M3-AC6 Detector/redaction exception inside the worker ⇒ run `blocked(redaction_failed)`, never continues unredacted.
- M3-AC7 Idempotence: redacting already-redacted text changes nothing.
- M3-AC8 Header dates extracted deterministically for all 3 layouts; absent ⇒ `missing`.
- M3-AC9 Redaction runs standalone (`redact(extracted_doc)`) with no DB/network — importable in a unit test **and** runnable as the worker entry point.
- M3-AC10 **Recall/precision are reported per category *and per recognizer*** (Presidio built-in vs custom vs propagation)
  and per score-threshold setting, **for `en_core_web_sm` (the selected model) — and for `en_core_web_lg` only if `sm` misses planted canaries** on the synthetic PHI evaluation corpus, together with model **load time, per-page redaction time and peak worker memory** measured inside the real worker; the chosen threshold and model (Q18) are selected by the stated rule (recall gating → lower over-redaction → smaller/faster; reject a model that exceeds the worker limits) and written to `docs/experiments/spacy-model-benchmark.md`; the 60 s / 1 GB initial limits are confirmed or changed there with the numbers.
- M3-AC11 No network access and no model download at runtime (test runs redaction with sockets disabled).
- M3-AC12 Only irreversible operators are configured; a test fails if any reversible Presidio operator (encrypt,
  hash-with-secret, mapping store) is present in the anonymizer config.
- M3-AC13 Header dates: `extract_header_dates()` returns date and source metadata together and runs **in the worker** on unredacted
  text before redaction; each persisted date has `page` + redacted-evidence snippet (contains the placeholder, not the
  date) + redacted span; a canary scan of DB/logs/traces/API finds **no unredacted source line**; absent date ⇒
  explicit `missing` with no provenance; works for all 3 layouts.
- M3-AC14 The extractor and redactor are separately testable; deleting the original-span metadata after redaction leaves
  provenance intact (the stored evidence does not depend on it).
- M3-AC15 **Ambiguous dates (05 §2.3):** each row of the §2.3 table is a test case — ISO, month-name, `13/04/2025`,
  `04/13/2025`, `05/05/2025` resolve with the documented `format_basis`; `03/04/2025` with no evidence ⇒ `uncertain`,
  `value:null`, `raw` preserved, `ambiguous_day_month`; same date with document-level evidence ⇒ resolved and the
  evidence recorded; conflicting evidence, two-digit year, invalid, partial, conflicting-candidate and unrecognised
  dates ⇒ `uncertain` with the right code; **no code path defaults to MM/DD or DD/MM** (a test greps/asserts there is no
  locale default); absent label ⇒ `missing`; V-D3 raised for every `uncertain` date.
- M3-AC16 **Redaction runs only in the worker:** an import/process test proves Presidio/spaCy are never imported in the API/supervisor process; the pipe result schema has **no field for unredacted text** (`extra=forbid`) and a test that tries to send one is rejected; planted canaries are absent from everything the supervisor holds (memory scan of the API process is not required — a patched pipe recorder and DB/log/trace scans are).
- M3-AC17 **Fail closed, zero LLM requests (ADR-19/25):** for each of — worker timeout, crash, memory-cap breach, isolation unavailable, malformed/oversize/wrong-protocol message, worker redaction exception, residual-scan hit, verification failure — the run ends with the documented status and code (`failed(extraction_timeout|worker_crashed|worker_memory_exceeded|worker_isolation_unavailable)`, `blocked(worker_protocol_error|redaction_failed|phi_gate_blocked|redaction_verification_failed)`) and the recording `ScriptedTransport` shows **zero** LLM requests; no worker or child process survives.
- M3-AC18 **Verification contract (ADR-25):** a supervisor-side test feeds forged/tampered results — wrong page count, missing/duplicate page, altered text with an old hash, wrong manifest hash, wrong `config_sha256`/model/version, `residual_scan.hits > 0` or `passed:false`, disallowed placeholder, evidence line not in the redacted page, evidence line containing the date value, oversize message — and each is rejected with `redaction_verification_failed`; a valid result passes and yields a `RedactedDocument`. The test documentation states the limit: it proves integrity/consistency, not completeness (R-37).
- M3-AC19 **Worker contents and isolation:** the worker's scrubbed environment contains no DB URL/API key/proxy; the worker package imports no DB or HTTP client (import-graph test); a canary file/env var the worker should not see is absent; the three-role split of 01 §2.1 is reflected in the trace (`redaction` stage events originate from the worker result, `verification` stage from the supervisor).
**Tests:** property/fuzz tests (hypothesis) around separators/case/spacing; per-category unit tests; adversarial
(name split across lines, OCR-style typos in labels, Unicode lookalikes); recall/precision report committed to
`eval/reports`.
**Manual:** upload report → inspect redacted text in dashboard; try a doc with an unusual layout and see if the gate blocks.
**Dependencies:** `presidio-analyzer`, `presidio-anonymizer`, spaCy + `en_core_web_sm` (and `en_core_web_lg` for the benchmark only; Q18 decided: start sm); hypothesis optional dev.

## M4 — LLM Extraction (single call) and Deterministic Validation (L)
**Goal:** end-to-end value: verified redacted text in → validated structured JSON out, via one directly-integrated free-provider LLM client (Groq, no provider abstraction layer, ADR-07).
**Scope:** Pydantic schema v1.1 (05) — **no confidence field**, mandatory per-field provenance, explicit value-kind handling
(§2.2) and ambiguous-value/date handling; **`agent/llm_client.py` — one module, one provider: Groq · `openai/gpt-oss-20b`** (free tier; selection record:
`docs/experiments/llm-model-selection.md`), tests via a scripted HTTP transport, nothing else imports the SDK. Starts with the **M4 live spike** (steps in the selection record; needs a free Groq key; results to `docs/experiments/groq-gpt-oss-20b-spike.md`): model ID resolves, strict JSON-schema output on the LLM-facing schema (05 §2.4), tool calling with one tool, structured-output-xor-tools confirmed, reasoning handling (`include_reasoning:false`), real free-tier limits and headers, and whether the SDK accepts an injected test transport (data-terms review is **not** part of the spike — deferred, R-16); **M4 single-shot uses strict structured output and no tools**; versioned extraction prompt; **single-shot** extraction with one schema-repair
retry; harness computes provenance spans; validators V-* (05) reporting readable codes; `extraction_results` table; V-P1 output PHI scan;
`llm_call` trace events with token usage (08; cost computed from the price config); dashboard: results table with value/unit/range/flag, per-field
provenance (page + highlighted redacted snippet), warnings panel, validation status badge.
**Out:** tool-using loop (M5), review actions.
**Acceptance criteria**
- M4-AC1 Pipeline end-to-end with `ScriptedTransport` on all dataset docs produces expected `result_json` rows (scripted).
- M4-AC2 Each validator has passing and failing unit tests (≥ 1 each); `validation_status` derivation correct.
- M4-AC3 Hallucinated value (not in snippet), fabricated snippet, wrong test↔value pairing, bad numeric parse, flag
  mismatch → each caught by its named rule.
- M4-AC4 Non-JSON / extra-field / wrong-type LLM output → one repair retry then `failed(invalid_output)`; the last
  JSON-parseable draft is stored with `validation_status = invalid_output` and approval refuses it; if no reply parsed
  as JSON, no `extraction_results` row exists.
- M4-AC16 **Provider capability evaluation recorded (ADR-07):** the spike report states pass/fail for each required capability (extraction quality on 3 synthetic documents against ground truth, strict structured output, tool calling with `submit_extraction`-style arguments, structured-xor-tools, reasoning exclusion, limits/headers); a **failed capability stops the milestone and returns to you** with the OpenRouter/DeepSeek alternative — it does not silently switch provider.
- M4-AC17 **Severity model (05 §3.1, ADR-24):** every rule in the classification table has a test showing its severity and effect — C-stop rules (V-S1 after repair retries, V-P1) end the run with no approvable result (V-S1 keeps its draft as `invalid_output`); C-reject rules store a result with `validation_status=failed` that approval refuses; W rules yield `passed_with_warnings` and change no value; **only V-N3 and date ambiguity set `status=uncertain`**, and a test fails if any other rule mutates a field's status; the model-supplied status cannot set `uncertain` by itself.
- M4-AC5 **LLM request capture test:** across the whole dataset, no PHI canary appears in any HTTP request the client
  sends (using a recording `ScriptedTransport` inside the real client); only synthetic redacted text from a **verified** `RedactedDocument` is ever sent.
- M4-AC6 Missing fields are explicit (`status: missing`) — a doc with no reference ranges yields `missing`, not `null`/guess.
- M4-AC7 **Modular but not multi-provider:** a test/lint check fails if any module other than `agent/llm_client.py`
  imports the LLM SDK/HTTP client for LLM calls, or if a provider base class/registry/`provider ==` branch exists; the
  model name is the only LLM setting read from config (changing it needs no code change). The Groq base URL is a constant in that module, not a setting.
- M4-AC8 One live smoke test (`-m llm_live`, off by default, synthetic doc, request-capped) passes against Groq with the pinned model
  using **strict structured output only** (no tools) and `include_reasoning:false`; the request is paced under the free-tier limits.
- M4-AC9 Token usage recorded on each `llm_call` event; run totals and cost are computed from events and the price
  config (no stored counters); totals match a hand-counted fixture (OBS-AC4).
- M4-AC18 **Finding format (05 §3, v0.5):** every finding in `validation_report` has `{rule, severity, row, test, field}`
  with a readable `rule` code; report-level findings (`ambiguous_date`, `no_result_rows`) have `row` and `test` null;
  `test` equals the `test_name` of row `row`; no finding contains a value.
- M4-AC10 **Provenance:** for every dataset document, every `present` field has page + snippet + harness-computed
  spans (V-G5); each span, when sliced from the stored `redactions.pages[].text` of that page, equals the snippet; a snippet
  not on the cited page, or a model-supplied span, is rejected.
- M4-AC11 **No model confidence:** the generated JSON Schema, the prompt, the DB columns and the API responses contain
  no confidence/certainty field (a test greps the schema and fails if one appears; **only `ocr_`-prefixed OCR-quality names, ADR-23, are allowed**, and none is in the LLM-facing schema or prompt); a model reply that includes one is
  rejected by `extra=forbid`.
- M4-AC12 Header dates carry `origin=deterministic_header` provenance (redacted evidence + page) produced locally in M3;
  V-G2 is not applied to them, the dashboard labels them accordingly, and a test proves the LLM request contains
  no date-field instruction/value and a model reply attempting to supply date provenance is rejected.
- M4-AC13 **Table-driven value cases (05 §2.2):** `13.5`, `< 0.5`, `> 100`, `Negative`, `Not detected`, empty value,
  `13,5`, `13.5 H`, `13.5 mg/dL` each produce exactly the documented representation (raw preserved; operator kept;
  qualitative kept; empty ⇒ `missing`; `13,5` ⇒ `unparsed`/`uncertain` + V-N3 with no numeric; flag and unit split out
  and not recomputed/converted); validators V-N1/N2/N3, V-M1, V-S2 each have a passing and a failing case.
- M4-AC14 Client behaviour: a 429 response (scripted, with `Retry-After`) ⇒ bounded backoff then `failed(provider_rate_limited)`; the client-side token pacer delays a request that would exceed the configured per-minute budget (no tight retry loop); a reply with
  a reasoning/thinking section is stripped before validation and absent from DB/trace; token usage is recorded on
  each `llm_call` event and the model in the run's `config_snapshot`; a truncated reply is recorded as `output_truncated`.
- M4-AC15 **Missing is never zero; printed form preserved (05 §2.2):** empty/whitespace/`--`/`N/A`/`ND`/`-` inputs yield
  `numeric = null` (never 0, NaN or ""); a printed `0`/`0.0` yields `numeric = 0` with `raw` intact; `13.50` keeps
  `raw:"13.50"`; `≤`/`≥` and `< 0.5` spacing preserved in `raw`; V-N4 and the character-for-character V-G2 each have a
  passing and failing case; the same holds for `reference_range.low/high` and dates.
**Tests:** unit, integration, API, LLM-output validation tests with fixed malformed responses, canary capture test.
**Manual:** upload synthetic report → see extracted table, warnings, quotes; tamper with `ScriptedTransport` output to see warnings fire.
**Dependencies:** the Groq Python SDK or `httpx` (decided in the spike; used by `llm_client.py` only). **[Q1: a free Groq API key is needed for the live spike; everything else runs on `ScriptedTransport`]**

## M5 — Bounded Agent Harness (M–L)
**Goal:** replace the single call with the bounded tool-using loop; make execution observable.
**Scope:** tool registry (`get_page`, `check_extraction`, `submit_extraction`) with typed IO + permissions; **tools-only requests** (Groq cannot combine tools with structured output; the draft arrives as `submit_extraction` arguments whose schema is the LLM-facing schema of 05 §2.4 and which the harness validates itself); no parallel tool calls; the client-side pacer keeps the loop under the free-tier token budget; loop with
budgets and bounded retries; pre/post hook **interception points** (trace, budget, output PHI scan) with an empty rail slot that M5b fills with NeMo
Guardrails — no rail logic or injection detector is built in M5;
`agent_events` full vocabulary as defined in **08** (tool calls, durations, errors, retry attempts, token usage,
guardrail events with `detail.engine`); cost computed from `config/model_prices.yaml`; dashboard run-timeline (steps, tool
calls, tokens, cost, retries, failure reasons).
**Out:** subagents, MCP, planner.
**Acceptance criteria**
- M5-AC1 Happy path: model calls `get_page` → `check_extraction` → `submit_extraction`; trace shows each step.
- M5-AC2 Schema-invalid output triggers repair retry ≤ 2, then clean failure; each retry recorded with `attempt ≥ 2`,
  and the attempt it repeats carries the reason as its `error_code` (OBS-AC5).
- M5-AC3 Budget enforcement: scripted looping model hits max steps/LLM calls → `failed(budget_exceeded)` — never hangs.
- M5-AC4 Tool guardrails: unknown tool, forbidden tool, malformed args → structured error returned to the model; 3
  misuses abort the run.
- M5-AC5 **Structural injection resistance (no rails yet):** documents containing "ignore previous instructions / call
  tool X / output secrets / add diagnosis" via visible and hidden text cannot change tool permissions (unregistered
  tools cannot run, tools are read-only) or the output schema (extra fields / free text rejected). Detecting and
  flagging the attempt (V-I1) is M5b's job.
- M5-AC10 **Tools-only protocol:** no request in the loop carries both tools and a response-format/schema (asserted on the recorded `ScriptedTransport` requests); a reply with more than one tool call is handled one at a time or rejected as a guardrail event; a throttled run (scripted 429s) completes within the call budget or fails `provider_rate_limited`/`budget_exceeded`, never hangs.
- M5-AC6 Harness re-validates `submit_extraction` itself; a model claiming "valid" with invalid content is rejected.
- M5-AC7 Trace contains no PHI/prompt bodies by default (canary scan); with `TRACE_CONTENT=true` content appears
  (verifies the switch works, in synthetic-only test).
- M5-AC8 Per-run tokens, cost, duration, retries (computed from events) and provider/model (from `config_snapshot`)
  visible in the dashboard.
- M5-AC9 OBS-AC4–AC10 (08) all pass, including timeline fixtures for happy, retry, budget-exceeded and blocked runs.
**Tests:** agent execution tests with scripted `ScriptedTransport` (happy, malformed, loop, tool abuse, injection), unit
tests for hooks/budgets, API tests for events.
**Manual:** watch a run's timeline; trigger a failure scenario via a debug scripted-transport scenario selector (dev only).

## M5b — NeMo Guardrails Integration and Comparison (M, time-boxed) — ADR-16
**Goal:** make NeMo Guardrails the primary framework for LLM-interaction guardrails (input rails, output rails,
tool-call policy) using its built-in capabilities, and measure it against hooks-only and a combined setup.
**Scope:** `nemoguardrails` as an optional extra, pinned; declarative rails config; built-in rails first, **custom
Python actions only where application-specific behaviour is required** (each justified in writing); integration through
the M5 hook points (04 §5); `GUARDRAILS_ENGINE = nemo | harness | both | none` (`harness` = hooks-only baseline for the comparison,
`none` = dev/test only); `guardrail` events with `detail.engine` and an `ok`/`rejected`/`warned` outcome; the three-arm comparison; findings document.
**Out:** a custom regex injection/jailbreak framework; moving file validation, PHI redaction/gate, execution limits or
output-schema validation into NeMo; letting NeMo own the conversation or the LLM calls; any "NeMo-only" experiment that
turns off an application-level security check.
**Acceptance criteria**
- M5b-AC1 Spike report (`docs/experiments/nemo-guardrails.md`): installs and runs on this machine (Windows, Python 3.13)
  or documents why not; which built-in rails exist and work in the pinned version; what it supports for tool-call
  policy; whether the checks can be called as a library; how its own LLM config routes through our single LLM
  client; what it logs.
- M5b-AC2 Input rail, output rail and tool-call policy are each expressed in NeMo config and enforced on scripted
  `ScriptedTransport` runs; the list of custom actions is complete and each has a justification.
- M5b-AC3 **No parallel framework:** a review check (grep + doc) shows no regex-based guardrail/jailbreak detector in
  `app/`; the only such heuristic lives under `eval/` as the arm-1 baseline.
- M5b-AC4 **Deterministic boundaries independent of NeMo:** with `GUARDRAILS_ENGINE=none` (and the extra uninstalled)
  the file-validation, PHI-redaction/gate, execution-limit (timeouts, budgets) and output-schema/grounding test suites
  all pass unchanged.
- M5b-AC5 **Three-arm comparison** (hooks only / NeMo only / combined) on the same injection, bait and
  malformed-output suite: catch rate, false-positive rate on clean documents, added latency, added tokens and rate-limit
  consumption, config/custom-code size. Same inputs per arm; report committed.
- M5b-AC11 **Application-level checks stay active in every arm:** in each of the three arms a test confirms file validation
  rejects a bad file, a planted canary is stopped by the PHI gate, the execution limits/budgets fire, and schema/grounding
  validation rejects a forged result. Arms differ **only** in the LLM-interaction rail engine; the report states this and
  the "NeMo only" arm is described and measured **only** as LLM-interaction guardrails (input rail, output rail, tool-call
  policy).
- M5b-AC6 Rails see only redacted content; canary scan over NeMo inputs, logs and traces is clean.
- M5b-AC7 Every rail decision is a `guardrail` event with `detail.engine` and an outcome (OBS-AC9); an input-rail hit surfaces
  as V-I1 on the result.
- M5b-AC8 NeMo can only add blocks: a case NeMo allows and a deterministic boundary blocks is still blocked.
- M5b-AC9 Any LLM-backed rail is an accounted `llm_call` (tokens, call budget) via our single LLM client, next to its `guardrail` decision event; none are
  enabled by default.
- M5b-AC10 Written recommendation: which rails to keep, where custom actions were needed, and what NeMo did not
  provide — decided with you before M6.
**Tests:** ScriptedTransport-driven (no live LLM, no spend); rail unit tests; canary scan; `none`-engine regression run.
**Manual:** open the run timeline; compare `engine=harness` vs `engine=nemo` decisions for the same injection document.
**Dependencies:** `nemoguardrails` (optional extra). **[Q19]**

## M6 — Evaluation and Model Benchmarking (M)
**Goal:** measure instead of guess; pick a cheap model with evidence.
**Scope:** dataset expanded (≈ 30–40 docs: layouts × {clean, scanned, photo-style, rotated, low-res} + adversarial +
missing-field + multi-page); `eval/run_eval.py` (CLI) running the *real pipeline* per **model** (config only, same single provider — no
second provider in the MVP); metrics from 07; markdown + JSON report; cost-per-document; regression baseline stored.
**Acceptance criteria**
- M6-AC1 One command evaluates a named model on the dataset and writes a report with per-variant metrics.
- M6-AC2 Metrics implemented and unit-tested on hand-made examples (field accuracy, row precision/recall, hallucination
  rate, provenance resolution rate, PHI recall per recognizer, PHI-leak count, validation-pass rate, cost, latency).
  No metric uses a model-reported confidence.
- M6-AC3 Two models **available on the same provider (Groq free tier)** compared on the **same** dataset in one report by
  changing only the model-name setting; tokens and latency per document shown (cost is 0 on the free tier; the price config is applied if a paid model is used). (Comparing across providers is out of MVP scope, ADR-07.)
- M6-AC4 PHI-leak count in LLM requests across the dataset must be **0**, or the eval run fails.
- M6-AC7 **OCR quality vs error (ADR-23):** the report correlates per-snippet `ocr` quality with field-level extraction errors on the OCR'd documents and states whether V-O1's threshold is useful; no LLM confidence is used anywhere.
- M6-AC8 **Limits and spaCy re-check (Q9, Q18):** the report restates measured per-document time and peak memory from real runs against the 60 s / 20 s / 1 GB initial limits and flags any document class that exceeded 50 % of a limit.
- M6-AC5 Thresholds proposed from the baseline and written into the spec (you approve the numbers).
- M6-AC6 Eval never calls the live LLM unless explicitly invoked; default cap on spend **and on request count**
  (free-tier rate limits): runs are throttled, honour `Retry-After`, and can resume after a daily cap without redoing
  finished documents.
**Manual:** read the report; sample ≥ 5 documents' outputs by eye against the PDFs (manual verification of ground truth).

## M7 — Review, Correction, Approval, History (M)
**Goal:** the human-in-the-loop workflow and audit trail.
**Scope:** review API (`POST /results/{id}/review`), field corrections with reason codes (stored in `reviews.corrections`, 03), re-validation on correction,
approve/reject, no free-text reviewer note (v0.5, R-12), audit entries for views/reviews, history view per document (runs,
statuses, reviews), reprocess action; dashboard review screen (warnings first; provenance — page + highlighted
redacted snippet — beside each field; edit inline; mark missing/uncertain; approve requires acknowledging warnings).
**Acceptance criteria**
- M7-AC1 Editing a field stores `{row, test, field, value, reason_code}` in the review's `corrections`; the original
  value stays in the immutable `result_json`; `apply_corrections` (pure, unit-tested) produces the final result on read;
  the corrected field keeps its machine provenance and is marked `corrected` (05 §2.1); corrections to header dates use
  `row`/`test` null and `field` = the date field.
- M7-AC2 Corrections re-run validators; approval blocked while any **critical (C)** finding remains (except where the reviewer explicitly marks the field missing/uncertain, 05 §3.1); warnings require acknowledgement but do not block.
- M7-AC3 Approve/reject recorded with actor/time; latest review determines displayed state; full history retained.
- M7-AC4 The review API accepts no free text: a request with a `note` or any unknown key is rejected (`extra=forbid`);
  correction `value`s are schema-validated field objects; the review screen warns not to type patient identifiers.
  Residual risk stated in R-12: a reviewer can still type PHI into a value field (Presidio is not loaded in the API process, ADR-19).
- M7-AC5 Audit log lists upload, redacted-text view, result view, review, reprocess; contains no PHI.
- M7-AC6 History page shows all runs and their outcomes, model/provider (from `config_snapshot`), tokens and cost (computed from events).
- M7-AC7 Reprocessing creates a new run; old runs and reviews remain.
**Tests:** unit (correction application), API, integration (audit completeness), frontend component tests, manual script.

## M8 — Hardening, End-to-End, Documentation (M)
**Scope:** startup sweeper for interrupted runs (Q11); file/DB consistency check; audit-log immutability trigger;
whole-system canary scan (DB dump, logs, traces, responses, provider captures); e2e workflow tests via API with
`ScriptedTransport` + a scripted dashboard walkthrough; resource-limit tests (many pages, huge image, concurrent uploads);
README, runbook, threat-model summary, ADRs promoted to `docs/adr/`; **optional:** redacted page-image derivative
(true redaction via PyMuPDF / burned-in boxes for images) with a "pixels cannot be recovered" test.
**Acceptance criteria**
- M8-AC1 Kill the server mid-run → on restart the run is `failed(interrupted)` and can be reprocessed.
- M8-AC2 Full-system canary scan finds zero planted identifiers outside the original-file store.
- M8-AC3 E2E: upload → process → review → approve passes for every clean dataset document using `ScriptedTransport`.
- M8-AC4 Fresh clone + README gets a new developer to a green test run and a working dashboard.
- M8-AC5 (optional) Redacted PDF has no extractable text/pixels of redacted regions (verified by re-OCR + text extraction).
- M8-AC6 Every item in 02 has a mapped mitigation or an explicit "accepted gap" entry.

---

## Definition of Done (per milestone, from CLAUDE.md §13)
Spec updated · implementation complete · automated tests green (output shown to you) · edge cases/negative tests covered
· manual dashboard test performed with notes · errors handled · security/PHI note written · docs updated · you approve.

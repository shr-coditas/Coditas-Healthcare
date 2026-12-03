# 01 — MVP Scope and Architecture

Status: Draft · Spec version: v0.8 (v0.8: M1 steps 5-6 as built, D13 in 09; v0.7: M1 step 4 as built, D12 in 09; v0.6: PyMuPDF pinned to 1.27.2 line, M1 intake rules in 06 — D11 in 09; v0.5: redaction spans checked in memory only, ADR-25 check codes, stage 4 output — D10 in 09).

## 1. MVP scope (proposed)

**In** (CLAUDE.md §2 items, with my sequencing notes):

1. Upload PDF/JPG/JPEG/PNG — M1
2. File validation (type by content, size, page count, safety) — M1
3. Local text extraction: PDF text layer + OCR fallback — M2
4. PHI detection and redaction (text) — M3
5. LLM field extraction (bounded) — M4/M5
6. Predefined JSON schema — M4 (05)
7. Deterministic validation — M4
8. React dashboard — thin from M1, grows every milestone
9. Review / correct / approve / reject — M7
10. History and audit trail — M1 (audit rows start) → M7 (UI)

**Added by me** (necessary for the learning goal, small): evaluation harness + model benchmark (M6), PHI-safe logging
with canary tests (M0), cost/token tracking (M5), a typed execution trace (08), NeMo Guardrails as the primary
LLM-guardrail framework with a three-arm comparison (M5b, ADR-16), and hard-timeout process isolation (ADR-19).

**Deferred inside the MVP** (can be cut without breaking the story): redacted page-image derivative (M8, optional),
second model on the same provider (M6), startup recovery polish (M8).

## 2. Architecture in one picture

```
 ┌──────────────┐   HTTP/JSON    ┌───────────────────────────────────────────────┐
 │ React + TS   │ ─────────────► │ FastAPI (modular monolith, 127.0.0.1 only)    │
 │ dashboard    │ ◄───────────── │                                               │
 └──────────────┘   polling      │  api/  ── thin routes, validation, audit      │
                                 │  pipeline/ ── orchestrator (state machine)    │
                                 │   ├ intake      validate + store original    │
 TRUST ZONE A (local, sees PHI)  │   ├ worker (child process): parse · OCR ·     │
 ═══════════════════════════════ │   │   detect + redact + residual scan (§2.1)  │
                                 │   ├ verify      supervisor checks (ADR-25)    │
 TRUST ZONE B (external)         │   └ validation  deterministic rules           │
 ═══════════════════════════════ │  agent/ ── bounded loop + tools + hooks       │
                                 │  agent/llm_client ── one provider (Groq)      │──► LLM API
                                 │  db/ ── SQLAlchemy + Alembic                  │    (redacted
                                 └───────────────┬───────────────┬───────────────┘     text only)
                                                 │               │
                                         PostgreSQL         storage/originals/  (filesystem,
                                         (no originals,      not served, uuid names)
                                          no raw text)
```

**Trust boundary rule:** exactly one code path crosses from Zone A to Zone B — the LLM client module — and it accepts
only a `RedactedDocument` object, which only the supervisor's verification function can construct, and only from a worker result that passed ADR-25 checks (ADR-04). Raw OCR/PDF text has a
different Python type and cannot be passed by accident; the type checker and a test enforce it.

### 2.1 Processes and who does what (v0.3; revised v0.4 — parsing, OCR, PHI detection and redaction all run in the worker)

Three roles, at most two OS processes at a time:

```
 ┌─ API process (uvicorn) ───────────────────────────┐        ┌─ Processing worker (child, 1 per document, Job Object) ─┐
 │ FastAPI routes — HTTP only                        │        │ PDF parse/validate · OCR (Tesseract) · header dates       │
 │    ▼ insert document + run(queued) → 202          │ spawn  │ PHI detect + redact (Presidio) · residual-PHI scan         │
 │ Supervisor (one background task, same process) ─────────────►│ RAW TEXT EXISTS ONLY HERE, in memory                      │
 │  • claims one queued run                          │ pipe   │ no DB · no network access granted · scrubbed environment   │
 │  • enforces deadlines; kills worker + children    │ ◄───── │ returns ONE schema-limited message: redacted pages,        │
 │  • VERIFIES the redaction result (fail closed)    │ result │ redaction records, header dates (redacted evidence only),  │
 │  • only after success: LLM client, validation,    │        │ verification block — there is no field for unredacted text │
 │    persistence                                    │        └────────────────────────────────────────────────────────────┘
 └───────────────────────────────────────────────────┘
```

| Role | Is | Responsible for | Explicitly **not** responsible for |
|------|----|-----------------|------------------------------------|
| **FastAPI** | the HTTP layer of the API process | request validation (size cap while streaming, magic-byte sniff), writing `documents`/`processing_runs`/`audit_log` rows, returning 202, serving status/events/results; calls the isolation helper for the intake open-test from a sync route (thread pool) so the event loop is never blocked | parsing beyond that, OCR, redaction, calling the LLM |
| **Supervisor** | a background task in the API process; **not** a separate service | claiming queued runs (single consumer), spawning the worker, assigning it to a Job Object, enforcing deadlines, classifying failures, **verifying the redaction result (ADR-25)**, trace events, then LLM client → validation → persistence; startup sweep (`failed(interrupted)`) | handling raw text; running parsers, OCR or Presidio |
| **Processing worker** | a short-lived `spawn`ed child process, **one per document** (no pool in MVP) | the whole untrusted-input and PHI-handling segment: PDF open/validate/text/render, OCR, header-date extraction, PHI detection and redaction, residual-PHI scan; returns a typed, schema-limited result | DB access, network access, LLM calls, validation, deciding its own timeout |

Consequences (explicit, so they can be challenged — trade-offs are in ADR-19):
- **Unredacted text exists only in the worker's memory** and dies with the process. The API process, supervisor, database, logs, traces and the LLM client never hold it (strengthens ADR-05).
- **The supervisor must receive a successful, verifiable redaction result before any LLM request is possible.** Worker failure, timeout, malformed result or failed verification **fail closed** (ADR-25).
- The 60 s / 20 s / 1 GB limits apply to everything inside the worker, including loading the spaCy model; they are **initial, configurable limits** to be validated with real workloads (Q9).
- **Concurrency in the MVP is 1** (one supervisor consumer, one worker at a time); uploads while busy queue.
- If the API process dies, the worker is killed with it (`KILL_ON_JOB_CLOSE`) and the run is swept to `failed(interrupted)` on the next start.
- "No DB/network" means none is **granted** (no handles, credentials or URLs in the worker's scrubbed environment; the worker package imports neither a DB nor an HTTP client; a test asserts both). Windows Job Objects do **not** block sockets, so this is a design-level control, not OS-enforced network blocking (ADR-19, R-37).

## 3. Pipeline stages

| # | Stage | Zone | Deterministic? | Output | Failure behaviour |
|---|-------|------|----------------|--------|-------------------|
| 1 | Intake validation | A | yes | accepted file or typed rejection reason | `rejected` (no run created for invalid files) |
| 2 | Store original | A | yes | file in `storage/originals/<uuid>`, `documents` row | upload fails atomically |
| 3 | Text extraction (**in the worker**) | A | yes | in-memory `ExtractedDocument` (pages, lines, word boxes, method, per-line OCR quality) — **never leaves the worker** | `failed(extraction_error)`, `failed(extraction_timeout)`, `failed(worker_*)`, or low-OCR-quality warning |
| 3b | Header dates (**before** redaction, in the worker) | A | yes | `HeaderDate{field, value, raw, status, ambiguity_reason, source}` returned together on *unredacted* text; the original line never leaves the worker; ambiguous dates are never silently interpreted (05 §2.1) | missing ⇒ explicit `missing`; ambiguous ⇒ `uncertain` |
| 4 | PHI detect + redact (**in the worker**) | A | yes (local ML NER + rules; no network) | redacted pages + in-memory redaction records (category, placeholder, span in the redacted text — checked by the supervisor, **not persisted**, ADR-27) — **Microsoft Presidio** (ADR-04); also turns each `HeaderDate.source` into redacted-only evidence (page, redacted line, span) | detector error ⇒ `blocked(redaction_failed)` — **never** continue unredacted |
| 5 | Residual-PHI scan (**in the worker**) | A | yes | scan result in the worker's verification block | re-run Presidio on redacted text; any hit ⇒ `blocked(phi_gate_blocked)` |
| 5b | **Verification (supervisor)** | A | yes | `RedactedDocument` constructed **only** here, after all ADR-25 checks pass | any failure ⇒ `blocked(redaction_verification_failed)` / `blocked(worker_protocol_error)`; **zero LLM requests** |
| 6 | LLM extraction (bounded agent) | **B** | no (LLM) | candidate JSON + trace | bounded retries, then best-attempt flagged / `failed` |
| 7 | Deterministic validation | A | yes | `validation_report` (critical/warning findings per field, 05 §3.1) | critical-stop ⇒ run ends; critical-reject ⇒ result stored `failed`, cannot be approved; warnings ⇒ flagged for review |
| 8 | Persist + `awaiting_review` | A | yes | `extraction_results` row | — |
| 9 | Human review | A | n/a | `reviews` + corrections + audit | re-validates corrections |

## 4. Proposed repository layout (created only after approval)

```
Coditas-Healthcare/
  CLAUDE.md
  specs/                      # this folder
  docs/adr/                   # decisions promoted from specs when implemented
  backend/
    app/
      api/                    # routes only; no business logic
      pipeline/               # intake, supervisor/orchestrator, verification (ADR-25), validation
      worker/                 # runs INSIDE the child process: parse, ocr_page(), header dates, redact, residual scan; imports no DB/HTTP client (ADR-19)
      agent/                  # loop, tools, hooks, budgets, prompts/
        llm_client.py         # the ONLY module that talks to the LLM (one provider — Groq, ADR-07); nothing else imports the SDK
      isolation.py            # run_isolated(): spawn worker, Job Object, deadline, kill tree (ADR-19)
      win_job.py              # ctypes Job Object calls only (v0.6, Windows)
      db/                     # models, session, alembic migrations
      core/                   # config, safe logging, error types
    tests/                    # unit/ integration/ api/ e2e/ ; data/synthetic/
    pyproject.toml
  eval/                       # runner, metrics, reports (not in the app's request path)
  frontend/                   # Vite + React + TypeScript
  docker-compose.yml          # postgres 16 only (ADR-26)
```

Rule: `api → pipeline → (agent, isolation, db)`; `pipeline` modules do not import each other sideways except through
typed data classes. This is what keeps ingestion/OCR/redaction/extraction/validation separable (CLAUDE.md §3).

## 5. Technology choices and dependency justification

CLAUDE.md §12 requires explaining each dependency. Nothing is installed until you approve this list.

| Dependency | Why | Alternative / trade-off |
|------------|-----|-------------------------|
| FastAPI + Uvicorn | Typed request/response models, auto OpenAPI docs (useful for learning), simple. | Flask: less typing help. Django: heavier than needed. |
| `pydantic-settings` (M0) | One typed `Settings` object read from environment / `.env`; avoids hand-rolled config loading and scattered `os.environ`. Same maintainers as Pydantic. | Plain `os.environ` reads: no typing/validation, easy to scatter. |
| `httpx` (dev/test, M0) | Required by FastAPI's `TestClient` for API tests; later the candidate HTTP client for the Groq integration (ADR-07). | `requests`: no `TestClient` support. |
| Pydantic v2 | Schema = contract for LLM output *and* API; produces JSON Schema for the prompt. | Hand-rolled validation: more code, more bugs. |
| SQLAlchemy 2 + Alembic + psycopg 3 | Mainstream Postgres stack, migrations are required by "document DB decisions". | Raw SQL: fine at this size but migrations/testing become manual. |
| PyMuPDF (`fitz`) | One library for PDF text, word boxes, page rendering to images, **true** redaction (removes underlying text), encryption/JS detection. **License is AGPL** — fine for a local learning tool; must be re-assessed for any commercial use. **v0.6: pinned `>=1.27.2,<1.28`.** Its damage signals (06 "M1 intake rules") were probed on this exact line, and PyMuPDF 2.x adds numpy, onnxruntime, networkx, pymupdf-layout and pymupdf4llm as hard dependencies we do not need. | `pypdf`+`pdfplumber`+`pdf2image`(needs Poppler): three dependencies, no true redaction. `pypdfium2`: permissive license, but no redaction. |
| Pillow | Image validation (`verify()`), decompression-bomb limit, EXIF stripping for derivatives. | None needed. |
| Tesseract + `pytesseract` (M2) | **Decided (Q3, ADR-22):** the only OCR engine; word boxes + confidences; runs in the worker. **Not installed on this machine** — Windows installer with `eng` data needed before M2. | RapidOCR (pip-only). Cloud OCR is **forbidden** (PHI). |
| Groq client (M4): official `groq` Python SDK **or** `httpx`, used by `agent/llm_client.py` only | Typed responses, tool-call parsing and retries for the **single** selected provider (ADR-07). Not an abstraction layer; no other provider is supported. Final choice SDK vs plain `httpx` is made in the M4 spike (step 7): the deciding criterion is whether tests can inject a scripted transport into the real client. | `httpx` directly (no SDK, ~60 more lines of request/response code) — acceptable since only one file uses it. |
| `psutil` (dev/test only) | Check in tests that no worker/child process survives a kill (ADR-19; the probe uses it). Not used by the app. | `ctypes`/`tasklist` checks; the app itself needs no extra dependency (Job Objects via `ctypes`). |
| pytest, pytest-cov, `hypothesis` (optional) | Required testing; hypothesis is useful for redaction fuzzing. | — |
| `presidio-analyzer` + `presidio-anonymizer` (M3) | **Primary PHI detector (v0.2).** Names, addresses, dates, phones, SSNs, emails, URLs/IPs vary too much for hand-written regex; Presidio gives maintained recognizers + NER, lets us add custom recognizers (MRN, accession, label-anchored fields) and per-document ad-hoc recognizers (name propagation), and its anonymizer does irreversible replacement. Runs fully locally. Open-source (MIT, to be re-verified at install). | Homegrown regex-only (rejected: brittle recall); cloud de-identification APIs (**forbidden**: would send PHI out). |
| spaCy + an English model (M3, via Presidio's NLP engine) | Presidio's NER backbone. **Decided (Q18): start with `en_core_web_sm`, benchmark against `en_core_web_lg` in M3, choose by measured recall and resource use.** Loads inside the worker (counts against its memory cap). Installed ahead of time; **no model download at runtime**. | Transformer NER models (higher recall, much heavier — revisit only if measured recall demands). |
| `nemoguardrails` (M5b) | **Primary framework for LLM-interaction guardrails** (ADR-16): input/output rails, tool-call policy. Heavy transitive dependencies, so it lives in its own optional extra — the app and the deterministic boundaries run without it. | A hand-built regex guardrail layer (**rejected**); hooks-only is kept just as a comparison baseline in `eval/`. |
| Faker + reportlab (dev only) | Generate synthetic patients and lab-report PDFs with known ground truth. | Hand-written fixtures don't scale to 40+ docs. |
| Ruff + mypy | Lint/format + type-check the trust-boundary types. | — |
| Vite + React + TypeScript + React Router | CLAUDE.md §8. | No state-management lib, no UI kit — plain CSS first. |
| Vitest + React Testing Library | Frontend unit tests. Playwright e2e **deferred**; manual dashboard testing per §11. | — |

**DB access style (decided before M0 code, v0.4):** **synchronous** SQLAlchemy 2 sessions with `psycopg` 3, used from plain `def` routes (FastAPI runs them in its thread pool) and from the supervisor thread. One session per request/unit of work via dependency injection; no async engine, no mixing of styles. *Why:* the workload is CPU/process-bound (worker, OCR), concurrency is 1, and sync code is simpler to read and test. *Trade-off:* each request holds a thread-pool slot while waiting on Postgres — irrelevant at this scale.

Not adding: Celery, Redis, LangChain/LlamaIndex (hides exactly the mechanics we want to learn), any ORM admin UI,
OpenTelemetry (trace shape is compatible; no dependency yet — 08).

## 6. API surface (sketch, finalised per milestone)

```
GET  /health
POST /documents                    multipart upload → document + run (202)
GET  /documents                    list with latest-run status
GET  /documents/{id}
POST /documents/{id}/runs          reprocess
GET  /runs/{id}                    status, stage, totals
GET  /runs/{id}/events             execution trace (no PHI)
GET  /runs/{id}/redacted-text      redacted pages (+ redaction summary)
GET  /runs/{id}/result             extracted JSON + validation report
POST /results/{id}/review          corrections + approve|reject
GET  /audit?target=...             audit entries
GET  /documents/{id}/original      audited; NOT used by UI (Q5)
```

## 7. Architectural decisions (plain English)

### ADR-01 Modular monolith, not services
*What:* one backend process with clear internal modules. *Why:* one developer, learning goal; network boundaries add
failure modes without teaching harness concepts. *Alternatives:* microservices (OCR service, redaction service) —
cleaner scaling, much more operational weight. *Trade-off:* harder to scale independently later; mitigated by the
module rules in §4.

### ADR-02 Deterministic pipeline with one bounded LLM step
*What:* stages 1–5 and 7–9 are ordinary code; the LLM only maps redacted text → structured rows. *Why:* every step
that can be made deterministic is cheaper, testable and explainable. *Alternative:* one big agent with OCR/redact
tools it chooses to call — more "agentic", but the model could skip redaction or call tools in the wrong order; unsafe
and costly. *Trade-off:* less autonomy; that's the point.

### ADR-03 (revised v0.4) In-process supervisor + out-of-process processing worker, DB-persisted status
*What:* upload returns 202; a **supervisor** task inside the API process drives each run one at a time; the **whole
raw-text segment** (parsing, OCR, header dates, PHI detection, redaction, residual scan) runs in a short-lived **child
worker process** per document (roles in §2.1; kill mechanics in ADR-19; verification contract in ADR-25); the UI polls
`runs/{id}`; status lives in Postgres. *Why:* no extra infrastructure (no Celery/Redis) while getting a hard-killable,
memory-capped boundary around hostile-file parsers *and* keeping raw PHI out of the API process.
*Alternatives:* everything in-process on a thread (a hung native parser cannot be stopped — rejected, ADR-19);
redaction in the supervisor (the v0.3 design — raw text then lives in the API process; see ADR-19 alternatives);
synchronous request (blocks the server); Celery+Redis (two new services); a separate always-on worker service.
*Trade-offs:* a crash of the API process loses in-flight work → startup sweep marks interrupted runs failed, user
reprocesses; per-document process start plus spaCy model load cost seconds (measured in M3, Q18); ~0.5 s spawn cost.

### ADR-04 (revised v0.4) Redaction as a typed gate, built on Presidio — running in the worker
*What:* `RedactedDocument` is a distinct type constructed **only by the supervisor's verification function** (ADR-25) from a worker result that passed its checks; the LLM client accepts only it. Detection and redaction **run inside the processing worker** (ADR-19), together with a residual scan that re-runs detection on the output and fails closed; the supervisor never sees raw text. spaCy model: start with `en_core_web_sm`, benchmark vs `en_core_web_lg` (Q18). Detection is **Microsoft Presidio**, run locally:
1. **Built-in recognizers + NER** (spaCy-backed) for names, locations/addresses, dates, phone numbers, emails, SSNs,
   URLs, IPs — the open-ended, variable categories we should not hand-roll.
2. **Custom Presidio recognizers** (pattern + context words, declared in config) for what is specific to lab reports:
   MRN, accession/specimen IDs, and **label-anchored** values (`Patient Name:`, `DOB:`, `Address:` … redact what
   follows). These are regexes, but *inside* Presidio, tested like any recognizer — not a parallel homegrown engine.
3. **Per-document name propagation:** names found by (1)/(2) become an ad-hoc recognizer for that document, so the
   same tokens are redacted in running headers/footers/free text on every page (case variants, `Last, First`).
4. **Allow-list** of test names/units to limit false positives (e.g. eponym test names read as PERSON, ranges read as
   dates), measured by the M3 precision corpus.
5. **Irreversible replacement only:** Presidio's anonymizer with fixed placeholders (`[NAME]`, `[DATE]`…). Reversible
   operators (encrypt/hash/mapping) are not configured, and a test asserts it.
*Why:* names, addresses, dates and identifiers appear in too many forms and layouts for a regex-first detector to be
our primary defence; Presidio is purpose-built, maintained, local, and extensible. *Alternatives:* homegrown regex
(rejected as primary — brittle recall); transformer NER or cloud de-identification (heavier / would send PHI out — the
latter forbidden). *Trade-offs:* heavier install (spaCy model, Q18); detection is probabilistic, so we **measure recall
and over-redaction** (T4) and keep the fail-closed gate; Presidio's detection scores are tuning inputs (threshold
chosen from M3 measurements, biased towards recall) and are not stored or shown (v0.2: no confidence anywhere).
Visual/image redaction with `presidio-image-redactor` is a candidate for the optional M8 derivative, to be evaluated
then.

### ADR-05 (revised v0.4) Never persist unredacted text — and never let it leave the worker
*What:* raw extracted text lives only in the **processing worker's memory** during parsing, OCR, header-date extraction and
redaction, and is discarded when the worker exits. It does not cross the pipe, reach the supervisor/API process, the DB,
logs, traces or the LLM client. The DB stores the redacted text (placeholders mark what was removed) **without the original values, offsets or lengths** (03 `redactions`, ADR-27). *Why:*
fewest copies of PHI, in the smallest, most disposable process; the original file is the single source, re-derivable by
reprocessing. *Alternative:* cache raw text to skip OCR on reprocess (saves seconds, adds a PHI copy). *Trade-off:*
reprocessing re-runs OCR; M2 (before redaction exists) therefore returns only page metadata (counts, method,
OCR quality), never text.

### ADR-06 Originals on the filesystem, referenced from the DB
*What:* `storage/originals/<uuid>` outside any served path, DB keeps only the key + SHA-256. *Why:* keeps PHI-bearing
blobs out of DB dumps/backups and out of the same table as derived data. *Alternative:* `bytea` in Postgres —
transactional and one backup, but bloat and mixed sensitivity. *Trade-off:* file/DB can drift → intake writes the
file first and the DB row second, and M8 adds a consistency check. *As built (v0.7):* the directory is the `storage_dir` setting; uploads stream to `storage/tmp/` first and are moved to `originals/<uuid>` on the same volume.

### ADR-07 (revised v0.4, user-directed) One free provider, integrated directly — no provider abstraction layer
*What:* the extraction component talks to **one** provider — **Groq**, model **`openai/gpt-oss-20b`** (free tier) — selected on the
evaluation in `docs/experiments/llm-model-selection.md`, **conditional on the M4 live spike** (key needed; pass/fail steps
listed there). There is **one concrete module**, `agent/llm_client.py`, the only code that imports the SDK/HTTP library,
builds requests, parses responses, strips reasoning text (`include_reasoning:false`, never stored/traced), paces
requests against the token-per-minute limit, and returns a plain data object `LLMResult{text, tool_calls, usage{input,
output}, model, latency_ms, stop_reason}`. It accepts only content derived from a verified `RedactedDocument`.
*Capability-driven design (from the evaluation):* strict structured output and tool use **cannot be combined** on Groq, so —
**M4 single-shot:** strict JSON-schema output, no tools; **M5 loop:** tools only, the final draft arrives as
`submit_extraction` arguments (no parallel tool calls; arguments validated by the harness, never trusted as strict).
The LLM-facing schema is a separate all-fields-required model (05 §2.4).
*What we deliberately do NOT build:* no base class/Protocol with multiple implementations, no registry/factory, no
`if provider == …`, no provider or base-URL switch, no second adapter, no multi-provider tests. Only the **model name** is
configuration.
*Modular enough for a later refactor:* everything LLM-specific is in that one file; callers depend on `LLMResult` and a plain
`client.complete(...)` signature, never SDK types; tests inject a scripted HTTP transport into the *real* client
(`ScriptedTransport`; **your rule: use the official Groq SDK if it lets us inject a scripted HTTP transport and test the real client; otherwise plain `httpx`** — decided in spike step 7); a check
asserts nothing else imports the SDK. If a second provider is ever needed, the interface is extracted **then**.
*Deviation from CLAUDE.md §6* ("model-provider abstraction") by your instruction; CLAUDE.md is not edited — I recommend
you update §6.
*Alternatives:* OpenRouter · `deepseek/deepseek-v3.2` (documented, not implemented: paid, tools + structured output
advertised together, request-level routing controls); a thin `LLMProvider` interface (v0.2 design, rejected by you);
LiteLLM/LangChain. *Trade-offs / known risks:* free limits (possibly 8K tokens/min, 200K/day — unconfirmed) throttle
experiments and the M6 evaluation (R-39); a 20B model's extraction quality is unmeasured (R-33); free-tier-specific data terms
and the DPA are unreviewed (deferred until non-synthetic data is considered, R-16); a later second provider means refactoring one file.

### ADR-08 Grounding check as the hallucination guard (revised v0.2)
*What:* every extracted field must carry **provenance** — source page plus a verbatim snippet of the *redacted* text
(05, ADR-17); deterministic code checks the snippet exists on that page, computes its location, and checks it contains
the test name and value. *Why:* the cheapest reliable defence against invented numbers, and it doubles as the
reviewer's evidence. *Alternative:* ask the model how confident it is, or ask a second LLM to verify — a self-reported
score is not evidence and a second call costs more and is itself fallible (§6 forbids "more agent calls" as a fix);
**model confidence is removed from the design entirely.** *Trade-off:* wrapped/multi-line rows need
whitespace-normalised matching; documented in 05.

### ADR-09 Dates handled locally (Q4) (revised v0.4)
*What:* header dates are extracted locally **before** redaction, inside the worker, by a function that returns value + source metadata
together; the redactor converts that source into redacted-only evidence; the original line is never stored; the LLM
never sees dates and is never asked for their provenance (05 §2.1). Dates are redacted before the LLM.
**Ambiguous dates are never silently interpreted** (Q22): numeric dates whose day/month order cannot be determined
become `uncertain` with the printed text preserved and a warning, rather than defaulting to US or non-US order. *Why:* consistent with "never send
PHI". *Alternative:* send dates to the LLM (simpler, violates Safe Harbor reading). *Trade-off:* a few more regex
rules and tests; dates in unusual layouts come back `missing` rather than guessed.

### ADR-19 (revised v0.4) Hard timeouts and PHI containment: parse, OCR, detect and redact in one killable worker
*Evidence:* `docs/experiments/adr-19-windows-job-object-probe.md` (script: `docs/experiments/adr-19-probe/job_object_probe.py`,
run on Windows 11 / Python 3.13.14, 2026-12-02). Roles and process model: §2.1 and ADR-03. Verification contract: ADR-25.

*Problem:* PyMuPDF has no timeout parameter; a Python thread (or `signal.alarm`, unavailable on Windows) cannot interrupt
native code; Tesseract's own `tessedit_timeout_milliseconds` defaults to off; `pytesseract(timeout=…)` covers only the
`tesseract` call, not PDF parsing, rasterising or image decoding. On Windows a plain `terminate()` of the worker
**leaves its child (`tesseract.exe`) running** (probe T1). v0.4 adds a second problem: in v0.3 the raw text crossed
the pipe into the API process; you asked to keep raw PHI inside the confined child.

*What (v0.4):* the supervisor runs **all of** PDF parsing/validation/text/render, image decode, OCR (Tesseract),
header-date extraction, **PHI detection and redaction (Presidio)** and the residual-PHI scan in **one processing worker**
(`multiprocessing`, `spawn`) confined by a **Windows Job Object** created with `ctypes` (no extra dependency). The
supervisor, not the worker, owns the deadline. The worker has **no database or network access granted** and returns one
schema-limited message of **redacted** content (ADR-25). **The supervisor allows no LLM request until it has received a
successful result and verified it; every failure path fails closed.**

**Lifecycle (the contract `run_isolated(fn, deadline, memory_cap)` implements):**
1. Create the Job Object with its limits (below). Start the worker in a state of its own making: it starts, imports nothing
   heavy (no spaCy, no parsers), opens no file and creates no process, and **blocks on a `go` message**. Its environment is
   scrubbed: no DB URL, no API key, no proxy settings, no credentials — only what it needs (e.g. `TESSERACT_CMD`, input path).
2. **Assign the worker to the job *before* sending `go`.** Only then does it load models and touch the document. (Probe T2 vs T2b:
   a child started before assignment **escapes** the job; the handshake removes any dependence on timing.) If assignment
   fails the run fails closed with `worker_isolation_unavailable` — it is never run unconfined.
3. Supervisor loop waits on `{pipe, process sentinel}` with a timeout (`multiprocessing.connection.wait`), draining
   messages; it stays responsive (probe T7).
4. Exactly one of these ends the loop: a final `result` message; a typed `error` message; the sentinel firing; or the deadline.
5. In a `finally`, the supervisor **always** closes the job handle (`KILL_ON_JOB_CLOSE`), which terminates the worker and
   every process it created, then joins the worker. Worker stdout/stderr are discarded (they may contain text).
6. Only a `result` message goes on to verification (ADR-25). Anything else ends the run; **no LLM request is made on any
   non-success path**.

**Job limits — initial, configurable defaults, to be validated with real parser workloads (M2-AC10, M3-AC10; Q9):**
| Limit | Initial setting | Purpose | Evidence |
|-------|-----------------|---------|----------|
| `KILL_ON_JOB_CLOSE` | on | whole-**process-tree** termination at deadline/crash/API exit | T2 |
| Child-process restriction | `ActiveProcessLimit` = 3 (worker + OCR child + one spare; tuned in M2); **no breakaway** flag set so children cannot leave the job | a hostile parser cannot fork-bomb; creating more processes fails with `OSError` (winerror 1816) | T3, T3b |
| Memory | **job-wide** `JobMemoryLimit` = **1 GB**, config, not per-process | one shared cap across worker **and** the OCR child; now also covers the spaCy model and Presidio | T4, T5 |
| Unhandled exceptions | `DIE_ON_UNHANDLED_EXCEPTION` | no error dialog can hold the worker alive | set in probe |
| Wall clock | supervisor deadline **120 s per document** (parse + OCR + redaction + residual scan + model load; raised from the initial 60 s after the M2-AC10 measurements, D16 in 09; M3 re-checks it with redaction and model load added), **20 s per OCR page** (`pytesseract timeout=`, `OMP_THREAD_LIMIT=1`) | hard guarantee + fast-fail layer | T7 |

These numbers are **starting points, not conclusions.** The probe proved the *mechanism* (kill, cap, restriction), not that 60 s /
20 s / 1 GB suit real workloads. M2 measures parsing/OCR on a range of synthetic PDFs and images; M3 measures spaCy model
load, redaction time and peak memory for `en_core_web_sm` and `en_core_web_lg` (Q18). If a limit proves wrong, it is changed
by configuration **and the spec is updated with the measurement**; if `lg` cannot fit the memory cap, either the cap is raised
or `lg` is rejected (selection rule, Q18).

**Failure classification (typed, codes only — no messages). All rows: zero LLM requests.**
| Observation | Run outcome / error code |
|-------------|--------------------------|
| Deadline reached, no final result | `failed` / `extraction_timeout` (job killed) |
| Worker reports `MemoryError` / allocation failure under the cap | `failed` / `worker_memory_exceeded` (T4) |
| Worker ends (sentinel fires / pipe breaks) **without** a final result; exit code recorded | `failed` / `worker_crashed(exit_code)` — also the classification for a native out-of-memory crash, which cannot always be told apart (T6) |
| Could not create/assign the job | `failed` / `worker_isolation_unavailable` (fail closed) |
| Worker returned a malformed / oversize / schema-violating message | `blocked` / `worker_protocol_error` |
| Worker's redaction raised an error | `blocked` / `redaction_failed` |
| Worker's residual scan found a hit | `blocked` / `phi_gate_blocked` |
| Supervisor verification failed (ADR-25) | `blocked` / `redaction_verification_failed` |
Note: a pipe error on its own is **not** a crash signal — a normal exit also closes the pipe (observed). Always decide by "did a
final result arrive first?". The supervisor never blocks on a pipe `recv()` without a timeout.

**Unexpected worker exits:** recorded as `error` trace events (08) with the exit code in `detail`; the run becomes `failed`; no
automatic retry (a crashing parser would just crash again), the user may reprocess.

**Trade-offs of moving redaction into the worker (the v0.4 decision), stated plainly:**
| Gain | Cost / risk |
|------|-------------|
| Raw text exists only in the confined, killable, disposable child; the API process, DB, logs and LLM client never hold it | **Per-document spaCy/Presidio load** (seconds; model memory counts against the 1 GB cap) — measured in M3 |
| Presidio/spaCy hangs or leaks are bounded by the same hard deadline and memory cap as the parsers | A bigger, heavier worker: more of the app's code (Presidio, spaCy, custom recognizers) now runs inside the confinement and must be importable there without a DB/HTTP client |
| One kill-and-classify mechanism for the whole untrusted/PHI segment | The supervisor must **trust a result produced by a process that handled hostile input** → ADR-25 verification checks structure and integrity, but **cannot prove redaction completeness** (R-37) |
| Fail-closed is simple to state: no verified result ⇒ no LLM request | "No network/DB" is **not OS-enforced** on Windows (Job Objects do not block sockets) — it is "none granted" plus tests (R-37) |

**Alternatives considered for the placement of redaction:**
- **A — one worker for parse + OCR + redact (chosen; approved in the round-4 review).** Smallest design that keeps raw PHI out of the API process.
- **B — two workers: parse+OCR, then redaction.** The redactor is isolated from hostile-file parsers, but raw text must then cross
  the supervisor between them (back to the v0.3 exposure) or go worker-to-worker (more plumbing). Rejected for the MVP; revisit if
  M3 shows the combined worker too big or if the single-worker forgery risk (R-37) must be reduced.
- **C — redaction in the supervisor (v0.3).** Cheaper and no model reload, but raw PHI lives in the API process and Presidio is
  bounded only by a cooperative budget. Superseded by your decision.

**As built in M1 (v0.6) — three implementation choices the text above did not spell out:**
- **JSON, not pickle, on the pipe.** The worker handles hostile input, so the supervisor never unpickles bytes it sent. Messages are length-capped JSON (`recv_bytes(max)`), accepted only as `{"kind":"result","value":…}` or `{"kind":"error","code":…}` with `code` from the closed set {`worker_memory_exceeded`, `worker_crashed`, `worker_protocol_error`}; `extraction_timeout` and `worker_isolation_unavailable` are supervisor-only. A target's exception is reported as `worker_crashed` **without its message**. Targets and results must therefore be JSON-serialisable (`"package.module:function"` plus JSON-able arguments).
- **Scrubbed environment by allowlist.** The worker is spawned with only `PATH`, `PATHEXT`, `SYSTEMROOT`, `SYSTEMDRIVE`, `WINDIR`, `COMSPEC`, `TEMP`, `TMP`, `TESSERACT_CMD`, `PYTHONUTF8` plus explicit extras; `DATABASE_URL`, API keys and `*_PROXY` never reach it. Trade-off: the parent's `os.environ` is swapped for the few milliseconds of process creation, under a lock.
- **Non-Windows fails closed.** `run_isolated` returns `worker_isolation_unavailable` off Windows instead of running the untested POSIX branch; the branch is added when it can be tested. The Job Object calls live in `app/win_job.py` (one extra file) so `isolation.py` stays platform-neutral.
Verified on this machine: with the job close disabled, a grandchild process survives the kill; with it enabled, it does not (negative control, 2026-12-03). `ActiveProcessLimit` 3 = the worker plus two children; the third child fails with Windows error 1816.

**Portability limits (stated, not abstracted):** Job Objects are Windows-only, so this MVP's isolation is **Windows-only
as tested**. `isolation.py` contains one `if sys.platform == "win32"` branch with a POSIX branch (`resource.setrlimit`
for memory, `start_new_session` + `os.killpg` for tree kill) that is **specified but untested on this machine**; no class
hierarchy or plug-in mechanism is introduced. Known gaps: memory limit is *commit* memory, not working set; no CPU-rate
limit (an optional CPU-time cap can be added); **no OS-level network or filesystem denial** (an AppContainer/low-integrity token
or container would be the hardening path, not MVP); behaviour when the API itself already runs inside another job (CI/IDE
terminals — nested jobs work on Windows 8+, untested); macOS has no reliable `RLIMIT_AS`; stronger isolation (container
per job, seccomp) is a hardening item, not MVP.

*Alternatives (mechanism):* threads/`concurrent.futures` timeouts (cannot stop native code); `signal.alarm` (not on Windows);
`pywin32`/`psutil` (extra dependencies for what `ctypes` does; `psutil` only in tests if needed); Docker per job
(strongest, heavy for an MVP); a pooled long-lived worker (avoids reloading spaCy per document, but a stuck/poisoned worker
must still be killed and restarted, and state could leak between documents — revisit if per-document load cost is unacceptable).
*Trade-offs:* ~0.5 s process start plus model load per document under `spawn`; results travel through a pipe (redacted content
only); more moving parts to test — accepted because R-18/R-19 and the PHI boundary depend on this control.

### ADR-25 (new v0.4) The supervisor verifies the worker's redaction result and fails closed
*What:* the worker returns **one** message (`extra="forbid"`, with `protocol_version`) and the supervisor builds a
`RedactedDocument` **only** from a message that passes the checks below. There is **no field for unredacted text** in the message
schema, so raw text cannot be returned by accident through the contract.

*Message contents:* pages (`page_no`, `redacted_text`, `text_source` = `pdf_text|ocr`, `ocr_mean_confidence`, per-line OCR
confidence for `ocr` pages (ADR-23), `sha256` of the redacted text); `manifest_sha256` over the page hashes; redaction records
**without values** (page, category, placeholder, character span in the redacted text, count) — used **only in memory**
for check 7 and then discarded; they are never persisted (v0.5, ADR-27); header dates (`value`, `raw`
printed form per 05 §2.3, `status`, `format_basis`, `ambiguity_reason`) with **redacted evidence only** (page, redacted line, span);
and a verification block `{redactor_version, presidio_version, spacy_model, config_sha256, residual_scan{passed, hits,
scanner_version}, page_count}`.

*Supervisor checks (all must pass; any failure ⇒ `blocked`, zero LLM requests).* The readable code in brackets is the
`verification` stage event's `error_code` (08, v0.5); the run's `error_code` is `worker_protocol_error` for check 1 and
`redaction_verification_failed` for checks 2–8.
1. Schema valid, `protocol_version` known, total size within a cap. [`message_schema_invalid`]
2. `status == ok`, `residual_scan.passed == true` and `hits == 0`. [`residual_scan_not_clean`]
3. `page_count` equals the page count recorded at intake; pages are contiguous and none missing. [`page_count_mismatch`]
4. Each page's `sha256` matches its text and the manifest hash matches the pages (integrity of what is persisted and sent). [`page_hash_mismatch`]
5. `redactor_version`, `presidio_version`, `spacy_model` and `config_sha256` equal what the supervisor expects from its own config
   (the worker cannot silently run with a weaker configuration). [`config_mismatch`]
6. Redacted text is printable text within size caps and contains placeholders only from the allowed set. [`invalid_redacted_text`]
7. Redaction records are consistent with the text (each span points at a placeholder of that category). Done in memory; the
   records are discarded afterwards (ADR-27). [`redaction_span_mismatch`]
8. Header-date evidence appears **verbatim** in the redacted page text and does **not** contain the date value. [`date_evidence_invalid`]

*What this does and does not prove (honest limit):* the checks prove the result is **well-formed, intact, produced by the expected
configuration, and self-reported clean**. They do **not** prove that no PHI remains: a defective or compromised worker could
report a clean scan falsely. Mitigations: the residual scan and redaction are tested independently with planted canaries
(M3), the worker has no DB/network granted, the same Presidio config hash is checked, and a **canary test** feeds the supervisor
a tampered/forged result to prove each check rejects it. **Optional hardening — deferred by your decision (round 4 review):** an independent residual
re-scan in the supervisor on the *redacted* text before the LLM call (cheap, but loads Presidio in the API process). Not in the MVP; revisit at M8.

*Fail-closed table:* see ADR-19 (all rows). Each is tested through a scripted transport asserting **zero LLM requests** (M3-AC17).

*Stages:* the worker covers `text_extraction`, `header_dates`, `redaction` and the residual `gate`; the supervisor adds a
`verification` stage (08).
*Alternatives:* trust the worker's message without checks (rejected — a worker that handled hostile input is not trusted);
sign the message with a key (the key would have to live in the worker — little value); full independent re-redaction in the
supervisor (stronger, needs raw text there — defeats the purpose). *Trade-offs:* verification is cheap and deterministic but not a
completeness proof; stated in R-37.

### ADR-22 (new v0.4) Tesseract is the only OCR engine in the MVP
*What:* OCR is a single function `ocr_page()` using Tesseract through `pytesseract`, run inside the worker. There is no OCR
interface, registry, engine switch or second engine. *Why:* OCR must be local (PHI), Tesseract is mature and returns word boxes and
confidences, and one engine keeps the evaluation honest. *Alternatives:* RapidOCR (pip-only, less common for this); cloud OCR
(**forbidden** — PHI); several engines behind an abstraction (rejected by you). *Trade-offs:* needs an OS install (not installed here;
Windows installer with `eng` data; path from `TESSERACT_CMD`; version recorded in `config_snapshot`); accuracy on low-quality scans is
limited and is measured, not assumed (07). Refactor to another engine, if ever needed, touches one function.

### ADR-10 Vertical slices with a thin dashboard from M1
*What/Why/Trade-off:* see T2. Slight UI rework per milestone, in exchange for manual verification everywhere.

(Database decisions are ADR-11–15 and ADR-27 (no redaction offsets, v0.5) in 03; harness decision ADR-16 (NeMo Guardrails) in 04; ADR-19 (hard timeouts and PHI containment), ADR-25 (redaction verification, fail closed) and ADR-22 (Tesseract only) above; ADR-23/ADR-24 (OCR quality, validation severity) in 05; ADR-26 (Docker Compose Postgres 16) in 03; provenance ADR-17 in 05;
trace structure ADR-18 in 08.)

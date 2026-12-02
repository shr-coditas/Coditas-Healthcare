# 03 — Database Design (PostgreSQL)

Status: Draft · Spec version: v0.4. Tables are introduced **per milestone** via Alembic migrations — not all at once.

## 1. Design principles

- Separate responsibilities (CLAUDE.md §7): documents, runs, redacted content, redaction records, results, reviews,
  agent events, audit.
- **No unredacted text, no PHI values in redaction records, no original blobs in the DB.**
- Immutability where it protects traceability: runs, redaction records, extraction results, events and audit rows are
  append-only. Human corrections go in *new* rows, never overwrite machine output.
- UUID primary keys (`gen_random_uuid()`), `timestamptz` everywhere, `created_at` default `now()`.
- Status/decision columns are `text` + `CHECK` constraints, not PG enums (enums are painful to migrate) — ADR-11.
- Foreign keys `ON DELETE RESTRICT`: nothing silently vanishes. (Deletion/retention is a deferred, documented gap.)

## 2. Entity relationships

```
documents 1───* processing_runs 1───* document_pages        (redacted text, per page)
                      │  1───* redaction_records            (what/where, never the value)
                      │  1───* agent_events                 (trace)
                      │  1───1* extraction_results 1───* reviews 1───* field_corrections
audit_log  (independent, append-only; references targets by type+id, no FK)
```

## 3. Tables

### `documents` (M1)
| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| label | text | generated `doc-xxxxxx` or user-typed; **not** the client filename (Q6) |
| file_ext | text CHECK in (pdf,jpg,jpeg,png) | from detected content, not trusted extension |
| detected_mime | text | from magic bytes |
| size_bytes | bigint CHECK > 0 | |
| sha256 | char(64) | index (duplicate detection, **not unique**, Q12) |
| page_count | int CHECK ≥ 1 | images = 1 |
| storage_key | text UNIQUE | relative key under `storage/originals/` |
| uploaded_by | text | `local-user` |
| created_at | timestamptz | |

### `processing_runs` (M1)
| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| document_id | uuid FK → documents | index |
| run_number | int | UNIQUE (document_id, run_number) |
| status | text CHECK in (queued, running, completed, failed, blocked) | `blocked` = fail-closed on PHI risk |
| current_stage | text | intake, text_extraction, header_dates, redaction, gate (worker residual scan), verification (supervisor, ADR-25), llm_extraction, validation, done — the first four-plus-gate stages execute in the worker (01 §2.1) |
| error_code | text NULL | machine code only (`extraction_timeout`, `worker_crashed`, `worker_memory_exceeded`, `worker_isolation_unavailable`, `worker_protocol_error`, `redaction_failed`, `phi_gate_blocked`, `redaction_verification_failed`, …) — no free-text messages; every code in the redaction/worker group means **zero LLM requests were made** |
| pipeline_version | text | git sha / semver |
| config_snapshot | jsonb | provider, model, prompt version, limits — **no secrets** |
| prompt_tokens / completion_tokens | int | rolled up from events (derived cache — events win, 08 §5) |
| llm_call_count / retry_count / guardrail_block_count | int | rolled up from events |
| cost_usd | numeric(10,6) | computed from the price config |
| started_at / finished_at | timestamptz NULL | |
| created_at | timestamptz | |

Index: `(document_id, run_number DESC)`, `(status)`.

### `document_pages` (M3) — redacted text only
| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| run_id | uuid FK | |
| page_no | int | UNIQUE (run_id, page_no) |
| redacted_text | text | the only text copy we keep |
| text_source | text CHECK in (pdf_text, ocr) | |
| ocr_mean_confidence | real NULL | 0–100; Tesseract word-confidence mean for the page — an **OCR engine measurement for review and evaluation, not LLM confidence** (ADR-23); NULL for `pdf_text` pages |
| line_ocr_confidence | jsonb NULL | per redacted line `[ {line_no, mean_conf, min_conf}, … ]`; NULL for `pdf_text`; harness-computed, used to compute the `ocr` quality object in provenance (05); no word text stored |
| char_count | int | |

### `redaction_records` (M3) — what was removed, **never the value**
| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| run_id | uuid FK | index |
| page_no | int | |
| category | text CHECK in (NAME, DOB, DATE, ADDRESS, PHONE, EMAIL, SSN, MRN, ACCESSION, ZIP, URL, IP, OTHER_ID) | |
| detector | text | which recognizer fired, e.g. `presidio:PERSON`, `presidio:PHONE_NUMBER`, `custom:mrn`, `custom:label_patient_name`, `propagation` (ADR-04) |
| start_char / end_char | int | offsets in the *original* page text (meaningful only with the original file) |
| bbox | jsonb NULL | for image/OCR redaction (M8) |
| placeholder | text | e.g. `[NAME]` |

Rationale: enough to audit and measure redaction, not enough to reconstruct anything. We do **not** store hashes of
values (low-entropy identifiers such as SSNs/phones are brute-forceable from a hash). **No score/confidence column
(v0.2):** Presidio's detection scores are used at runtime only to apply the configured threshold; they are not stored
or displayed.

### `extraction_results` (M4) — immutable machine output
| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| run_id | uuid FK UNIQUE | one result per run |
| schema_version | text | |
| result_json | jsonb | validated against the Pydantic schema (05); includes per-field `provenance` (page, redacted snippet, spans — ADR-17). No separate provenance table: it is validated against the immutable `document_pages` of the same run. |
| validation_status | text CHECK in (passed, passed_with_warnings, failed) | |
| validation_report | jsonb | list of `{rule, severity, field_path, message_code}` |
| created_at | timestamptz | |

### `reviews` and `field_corrections` (M7)
`reviews`: id, extraction_result_id FK, reviewer (`local-user`), decision CHECK in (approved, rejected),
note (redacted before save), final_result_json jsonb (= result_json + corrections, re-validated),
final_validation_status, created_at. A result may have several reviews over time; the **latest** wins (index
`(extraction_result_id, created_at DESC)`).
`field_corrections`: id, review_id FK, field_path text, original_value jsonb, corrected_value jsonb,
reason_code text CHECK in (ocr_error, llm_error, missing_in_extraction, other). Gives us the human-feedback signal
for evaluation.

### `agent_events` (M2 for stage events; M5 for agent/tool events) — structure defined in 08
Flat rows, tree via `parent_seq`. Columns exist for what we filter/join/sum on (ADR-12); type-specific extras go in
`detail`, which is validated by the per-type Pydantic model (`extra=forbid`).

| Column | Type | Notes |
|--------|------|-------|
| id | bigserial PK | |
| run_id | uuid FK | index `(run_id, seq)` |
| seq | int | gapless per-run order; UNIQUE (run_id, seq) |
| parent_seq | int NULL | references an earlier `seq` of the same run (CHECK `parent_seq < seq`) |
| ref_seq | int NULL | `stage_finished` → its `stage_started` |
| trace_schema_version | text | `"1"` |
| event_type | text CHECK in (stage_started, stage_finished, llm_call, tool_call, guardrail, validation, budget_exceeded, error) | |
| name | text | stage / tool / rail / rule-group name |
| stage | text | |
| started_at | timestamptz | |
| duration_ms | int | |
| outcome | text CHECK in (ok, error, rejected, skipped) | |
| error_code / error_category | text NULL | codes only; category CHECK in (input, extraction, redaction, provider, validation, guardrail, budget, internal) |
| retryable | boolean NULL | |
| attempt | int NOT NULL DEFAULT 1 | CHECK ≥ 1 |
| retry_of_seq | int NULL | set iff attempt > 1 (CHECK) |
| tool_name / tool_permission | text NULL | |
| provider / model | text NULL | |
| input_tokens / output_tokens | int NULL | |
| cost_usd | numeric(10,6) NULL | |
| guardrail_engine | text NULL CHECK in (harness, nemo) | for the M5b comparison |
| guardrail_action | text NULL CHECK in (pass, block, warn) | |
| detail | jsonb | **allowlisted metadata only** (counts, sizes, rule ids, price version, stop reason). Prompt/response bodies only when `TRACE_CONTENT=true`. |
| created_at | timestamptz | |

Indexes: `(run_id, seq)`, `(run_id, event_type)`, `(provider, model)` for cost/latency reports.
(v0.2: `retry` is now an attribute — `attempt`/`retry_of_seq` — instead of a separate event type; `validation_failed`
and `guardrail_triggered` became `validation` and `guardrail` events carrying an outcome.)

### `audit_log` (M1, extended M7)
id bigserial, actor text, action text CHECK in (document_uploaded, document_rejected, run_started, redacted_text_viewed,
original_accessed, result_viewed, review_submitted, run_reprocessed), target_type text, target_id uuid, detail jsonb
(no PHI), created_at. Append-only by convention in MVP; a DB trigger/`REVOKE UPDATE, DELETE` is a hardening item (M8).
*Different from `agent_events`:* audit answers "who did what to which record"; events answer "what did the harness do".

## 4. Not stored (deliberately)

Raw/unredacted text; PHI values in redaction records; client filenames; original bytes; API keys; full prompts (by
default); LLM chain-of-thought.

## 5. Decisions

- **ADR-11 `text`+`CHECK` instead of PG enums** — easier migrations; costs a `CHECK` rewrite when adding a value.
- **ADR-12 `jsonb` for result/report/detail, relational for everything we filter/join on** — the extraction schema will
  change during learning; relational columns stay stable. Alternative (fully normalised `lab_results` rows) is deferred
  until we need to query across documents (we don't in MVP).
- **ADR-13 Status lives on the run, review state on reviews; no denormalised status on `documents`** — avoids two
  sources of truth. The list endpoint joins to the latest run (index above makes this cheap).
- **ADR-14 Evaluation results are files (`eval/reports/*.json|md`), not tables** — they're experiment artefacts, not
  application state.
- **ADR-15 Separate `agent_events` and `audit_log`** — different retention and access needs later.
- **ADR-18 (08) Trace as typed flat rows with `parent_seq`** — see 08 for rationale.
- **Redacted pages are immutable** — `document_pages` rows are never updated after the run's redaction stage, because
  provenance spans (05, ADR-17) are offsets into them. Reprocessing writes new pages under a new run.

- **ADR-26 (new v0.4) Local PostgreSQL 16 via Docker Compose.** One `docker-compose.yml` with a single service (`postgres:16`), host port bound to `127.0.0.1` only, a named volume, a healthcheck, credentials from an uncommitted `.env` (`.env.example` committed). *Why:* reproducible, no native install, matches the "no extra infrastructure" principle (Postgres is the only service). *Alternatives:* native Windows install (works, but version drift and harder to reset); SQLite (rejected: CLAUDE.md §7 requires PostgreSQL). *Trade-offs:* requires Docker Desktop running — checked 2026-12-03: CLI 29.6.1 / Compose v5.2.0 installed, **daemon not running**; the M0 environment check reports this (M0-AC7). Data is synthetic only, so the volume is disposable.

## 6. Test database

Separate `healthcare_test` database in the same container; each test session runs migrations on it, each test uses a
transaction rolled back at the end. A test asserts `alembic upgrade head` → `downgrade base` → `upgrade head` works.

## 7. Local database service (v0.4)

`docker compose up -d postgres` starts PostgreSQL 16 on `127.0.0.1:5434` (host port from `POSTGRES_PORT`; 5432/5433 are used by other local projects on this machine); two databases are created on first start: the dev database and `healthcare_test` (§6). Credentials come from `.env` (never committed). `docker compose down -v` resets everything. Migrations are applied with Alembic by the app/test setup, not by container init scripts, so the schema has a single source of truth (ADR-26).

# 03 — Database Design (PostgreSQL)

Status: Draft · Spec version: v0.9 (v0.9: processing_runs.extraction_summary, D15 in 09; v0.8: no change beyond the version; v0.7: audit_log detail/target values as built, D12 in 09; v0.6: `documents.label` is generated only). Tables are introduced **per milestone** via Alembic migrations — not all at once.

**v0.5 (schema simplification, D10 in 09):** 9 tables / ~75 columns → **7 tables / 55 columns**. `document_pages` and
`redaction_records` merged into `redactions` (one row per run, pages as jsonb, no character offsets);
`field_corrections` folded into `reviews.corrections`; run rollup counters removed (computed from events);
`agent_events` trimmed to 14 columns with type-specific data in a typed `detail`. This is a learning MVP, not a
production schema: jsonb is used for lists that are always read with their parent and never queried on their own.

## 1. Design principles

- One table per responsibility named in CLAUDE.md §7 — documents, processing runs, redaction (redacted text with
  placeholders), extracted results, review feedback, agent execution events — plus the basic audit trail (§2 item 10).
- **No unredacted text, no PHI values, no character offsets into original text, no original blobs in the DB.**
- Immutability where it protects traceability: `redactions`, `extraction_results`, `reviews`, `agent_events` and
  `audit_log` are append-only. Human corrections go in *new* review rows, never overwrite machine output.
- UUID primary keys (`gen_random_uuid()`) except the two append-only logs (`bigserial`), `timestamptz` everywhere,
  `created_at` default `now()`.
- Status/decision columns are `text` + `CHECK` constraints, not PG enums (enums are painful to migrate) — ADR-11.
- jsonb columns are validated by a Pydantic model (`extra="forbid"`) before insert; the DB stores only what that
  model allows (ADR-12).
- Foreign keys `ON DELETE RESTRICT`: nothing silently vanishes. (Deletion/retention is a deferred, documented gap.)
- No stored value that can be computed from another stored value (no rollup counters, no stored merged review result).

## 2. Entity relationships

```
documents 1───* processing_runs 1───0..1 redactions          (redacted pages; written only if the PHI gate passed)
                      │  1───0..1 extraction_results 1───* reviews   (latest review wins)
                      │  1───*    agent_events                (trace)
audit_log  (independent, append-only; references targets by type+id, no FK)
```

## 3. Tables

### `documents` (M1) — the original file's metadata (the bytes live on disk, ADR-06)
| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| label | text NOT NULL | **generated only**, `doc-` + 6 hex characters (v0.6: a typed label is free text where a patient name could be entered — the reason we do not keep the filename either, Q6); not unique; **not** the client filename |
| file_type | text NOT NULL CHECK in (pdf, jpeg, png) | from **detected** content (magic bytes), not the client extension; `.jpg` and `.jpeg` both map to `jpeg` |
| size_bytes | bigint NOT NULL CHECK > 0 | |
| sha256 | char(64) NOT NULL CHECK `~ '^[0-9a-f]{64}$'` | index (duplicate detection, **not unique**, Q12). v0.6: the CHECK was added during M1 step 1 because `char(64)` silently space-pads short values, which would make a hash miss its duplicate |
| page_count | int NOT NULL CHECK ≥ 1 | images = 1 |
| storage_key | text NOT NULL UNIQUE | relative key under `storage/originals/` |
| created_at | timestamptz NOT NULL | |

Rejected uploads create **no** `documents` row and no file; the rejection is shown on the upload form and recorded
only as an `audit_log` row (`document_rejected`, reason code in `detail`) — M1-AC3, M1-AC7.

### `processing_runs` (M1) — one attempt to process a document
| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| document_id | uuid NOT NULL FK → documents | |
| status | text NOT NULL CHECK in (queued, running, completed, failed, blocked) | `blocked` = fail-closed on PHI risk. "Awaiting review" is not a status: it is `completed` + a result with no review (ADR-13) |
| current_stage | text NULL | intake, text_extraction, header_dates, redaction, gate, verification, llm_extraction, validation, persist, done — the stages up to `gate` execute in the worker (01 §2.1) |
| error_code | text NULL | readable machine code only (`extraction_timeout`, `worker_crashed`, `worker_memory_exceeded`, `worker_isolation_unavailable`, `worker_protocol_error`, `redaction_failed`, `phi_gate_blocked`, `redaction_verification_failed`, `invalid_output`, `budget_exceeded`, `provider_rate_limited`, `interrupted`, …) — no free text; every code in the worker/redaction group means **zero LLM requests were made** |
| extraction_summary | jsonb NULL | **(M2, v0.9)** metadata about the text-extraction stage, **never text**: `{"page_count", "pages": [{page_no, text_source (pdf_text\|ocr), ocr_confidence (0-100\|null), line_count, word_count, rotation_corrected (0\|90\|180\|270), warnings: [code], duration_ms}], "warnings": [code], "ocr": {"engine","version"}\|null}`; validated by a Pydantic model (`extra=forbid`) before it is stored; null until the stage succeeds. In M3 the per-page view is derived from `redactions.pages`, and this column stays as the stage's measurement record |
| config_snapshot | jsonb NOT NULL | pipeline version (git sha), trace schema version, provider, model, prompt version, limits, Presidio/spaCy/Tesseract versions, guardrail engine — **no secrets** |
| started_at / finished_at | timestamptz NULL | |
| created_at | timestamptz NOT NULL | |

Indexes: `(document_id, created_at DESC)` (latest run per document; "run 2 of doc-ab12" is `row_number()` over this),
`(status)`. Token, call, retry and guardrail totals are **computed from `agent_events`** (08 §5), not stored here.

### `redactions` (M3) — the redacted text, the only text copy we keep
| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| run_id | uuid NOT NULL FK UNIQUE | one per run; written **only** after the supervisor's ADR-25 verification passed. A `blocked` run has no row |
| pages | jsonb NOT NULL | `[{page_no, text, text_source, ocr_confidence, line_ocr}]` — see below |
| created_at | timestamptz NOT NULL | |

`pages` element (Pydantic model `RedactedPage`, `extra=forbid`):

| Key | Type | Notes |
|-----|------|-------|
| `page_no` | int ≥ 1 | contiguous 1…`documents.page_count` |
| `text` | string | redacted page text with placeholders (`[NAME]`, `[DATE]` …); provenance spans (05) are offsets into this string |
| `text_source` | `pdf_text` \| `ocr` | |
| `ocr_confidence` | number 0–100 \| null | Tesseract word-confidence mean for the page — an **OCR engine measurement, not LLM confidence** (ADR-23); null for `pdf_text` |
| `line_ocr` | `[{line_no, mean_conf}]` \| null | per redacted line, Tesseract word-confidence mean; null for `pdf_text`; used to compute the provenance `ocr` object (05 §2.1); no word text stored |

**What was redacted** is read from the text itself: each placeholder marks one removed value and its category, so the
dashboard's "counts per category per page" are computed by counting placeholders. No offsets into the original text,
no lengths of removed values, no hashes and no detector scores are stored. Which Presidio recognizer fired is an
evaluation question (M3-AC10), answered from the eval run's in-memory results and written to `eval/reports`, not to
the DB.

### `extraction_results` (M4) — immutable machine output, one per run
| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| run_id | uuid NOT NULL FK UNIQUE | |
| schema_version | text NOT NULL | `1.1` (05) |
| result_json | jsonb NOT NULL | lab rows + per-field provenance (page, redacted snippet, harness-computed spans, `ocr` quality — ADR-17) + header dates (`origin = deterministic_header`, merged by the harness, 05 §2.1). Validated against the harness Pydantic model, **except** when `validation_status = invalid_output`, where it is the last draft that parsed as JSON (kept for inspection, never approvable) |
| validation_status | text NOT NULL CHECK in (passed, passed_with_warnings, failed, invalid_output) | `invalid_output` = schema-invalid after the bounded repair retries (05 §3.1); the run is `failed(invalid_output)`. If no reply parsed as JSON at all, no row is written |
| validation_report | jsonb NOT NULL | `[{rule, severity, row, test, field}]` — `rule` is the readable code (05 §3); `row`/`test` are null for report-level findings |
| created_at | timestamptz NOT NULL | |

`validation_report` examples:
```jsonc
{"rule": "value_not_in_snippet", "severity": "critical", "row": 4,    "test": "Glucose", "field": "value"}
{"rule": "ambiguous_date",       "severity": "warning",  "row": null, "test": null,      "field": "collection_date"}
{"rule": "no_result_rows",       "severity": "critical", "row": null, "test": null,      "field": "results"}
```
`row` is the result's `row_id`; `test` repeats the row's `test_name` as a guard (a mismatch between `row` and `test`
means the finding points at the wrong row and is a bug). Values are never written into the report.

### `reviews` (M7) — human feedback; several per result, latest wins
| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| extraction_result_id | uuid NOT NULL FK | index `(extraction_result_id, created_at DESC)` |
| decision | text NOT NULL CHECK in (approved, rejected) | |
| corrections | jsonb NOT NULL DEFAULT '[]' | `[{row, test, field, value, reason_code}]` — see below |
| final_validation_status | text NOT NULL CHECK in (passed, passed_with_warnings, failed) | validators re-run on `result_json` + `corrections` |
| created_at | timestamptz NOT NULL | |

`corrections` element (Pydantic `Correction`, `extra=forbid`): `row` (int \| null), `test` (string \| null), `field`
(e.g. `value`, `unit`, `reference_range`, `flag`, `collection_date`), `value` (the replacement field object, e.g.
`{"status":"present","raw":"13.2"}` or `{"status":"uncertain"}`), `reason_code` CHECK in (`ocr_error`, `llm_error`,
`missing_in_extraction`, `other`). The machine value is not copied: it is in the immutable `result_json`.

The **final result is computed, not stored**: `apply_corrections(result_json, corrections)` — a pure, deterministic,
unit-tested function. A corrected field keeps its machine provenance and is marked `corrected: true` (05 §2.1).
There is **no free-text note** (it would need Presidio in the API process, which ADR-19 forbids); the reason code is
the explanation. Who reviewed is in `audit_log.actor`.

### `agent_events` (M2 for stage events; M5 for agent/tool events) — structure defined in 08
Flat rows, tree via `parent_seq` (ADR-18). Columns exist for what we filter, order or sum on; everything
type-specific is in `detail`, validated by the per-type Pydantic model (`extra=forbid`).

| Column | Type | Notes |
|--------|------|-------|
| id | bigserial PK | |
| run_id | uuid NOT NULL FK | |
| seq | int NOT NULL | per-run order, UNIQUE (run_id, seq); a stage **reserves** its seq when it starts and its row is inserted when it ends (08 §2) |
| parent_seq | int NULL | the enclosing stage's seq; CHECK `parent_seq < seq` |
| event_type | text NOT NULL CHECK in (stage, llm_call, tool_call, validation, guardrail, budget_exceeded, error) | |
| name | text NOT NULL | stage / tool / rail / rule-group name |
| outcome | text NOT NULL CHECK in (ok, error, rejected, skipped, warned) | `warned` = a guardrail or validation that flagged but did not block |
| error_code | text NULL | readable code, e.g. `output_truncated`, `budget_max_llm_calls`, `tool_not_allowed`; required when outcome ∈ (error, rejected) |
| attempt | int NOT NULL DEFAULT 1 | CHECK ≥ 1 |
| duration_ms | int NOT NULL | CHECK ≥ 0 |
| input_tokens / output_tokens | int NULL | `llm_call` only (CHECK) |
| detail | jsonb NOT NULL DEFAULT '{}' | per type, all keys required: `tool_call` `{"tool_name"}` · `validation` `{"failed_rules":[{rule,row,test,field}]}` · `guardrail` `{"engine":"nemo"\|"harness"}` · all others `{}` |
| created_at | timestamptz NOT NULL | when the row was written = when the step ended; the step started at `created_at − duration_ms` |

Indexes: `(run_id, seq)` (unique), `(run_id, event_type)`.

### `audit_log` (M1, extended M7) — who did what to which record
| Column | Type | Notes |
|--------|------|-------|
| id | bigserial PK | |
| actor | text NOT NULL | `local-user` (Q15) |
| action | text NOT NULL CHECK in (document_uploaded, document_rejected, run_started, redacted_text_viewed, original_accessed, result_viewed, review_submitted, run_reprocessed) | |
| target_type / target_id | text NULL / uuid NULL | null for `document_rejected` (nothing was stored); otherwise `target_type = document` for M1 actions (v0.7) |
| detail | jsonb NOT NULL DEFAULT '{}' | codes only, no PHI, e.g. `{"reason": "unsupported_type"}`; a 503 rejection also carries `"worker_code"` (v0.7) |
| created_at | timestamptz NOT NULL | |

Index: `(target_type, target_id, created_at DESC)` for a record's history. Append-only by convention in the MVP; a DB
trigger/`REVOKE UPDATE, DELETE` is a hardening item (M8).
*Different from `agent_events`:* audit answers "who did what to which record"; events answer "what did the harness do".

## 4. Not stored (deliberately)

Raw/unredacted text; PHI values; character offsets into the original text or lengths of removed values; detector
scores; client filenames; original bytes; API keys; full prompts (by default); LLM chain-of-thought; reviewer free
text; derived totals (token/call/retry counts, merged review result).

## 5. Decisions

- **ADR-11 `text`+`CHECK` instead of PG enums** — easier migrations; costs a `CHECK` rewrite when adding a value.
- **ADR-12 (revised v0.5) `jsonb` for lists read with their parent, relational for what we filter/join/sum on.**
  Redacted pages, corrections, the validation report, result rows and event details are jsonb, each validated by a
  Pydantic model before insert. *Why:* they are always read together with their parent row and never queried alone in
  the MVP; one row is simpler to write atomically and to keep immutable. *Alternatives:* one table per list
  (`document_pages`, `redaction_records`, `field_corrections` — the v0.4 design): plain SQL `GROUP BY`, per-row FKs, more
  tables, migrations and joins. *Trade-offs:* cross-document questions ("NAME redactions across all documents") need
  `jsonb_array_elements`; a field that later needs filtering is promoted to a column by a migration. Evaluation is
  file-based anyway (ADR-14).
- **ADR-13 Status lives on the run, review state on reviews; no denormalised status on `documents`** — avoids two
  sources of truth. The list endpoint joins to the latest run.
- **ADR-14 Evaluation results are files (`eval/reports/*.json|md`), not tables** — they're experiment artefacts, not
  application state.
- **ADR-15 Separate `agent_events` and `audit_log`** — different retention and access needs later.
- **ADR-18 (08) Trace as typed flat rows with `parent_seq`** — see 08 for rationale.
- **ADR-27 (new v0.5) No redaction offsets in the database.** *What:* redaction is recorded only as placeholders in the
  redacted text. *Why:* offsets into the original text point at text we never store and reveal the length of each
  removed value; offsets into the redacted text are checked by the supervisor **in memory** before anything is saved
  (ADR-25 check 7) and nothing after that needs them; category counts come from the placeholders. *Alternatives:*
  per-redaction rows with original-text offsets (v0.4); per-page summary rows with detector names (dropped — the
  recognizer breakdown is an evaluation output). *Trade-offs:* placeholder counting can be inflated if a document
  literally prints a placeholder-shaped string such as `[NAME]`; ADR-25 check 6 restricts placeholders to the allowed
  set, and the count is labelled "placeholders in text".
- **Redacted pages are immutable** — a `redactions` row is never updated, because provenance spans (05, ADR-17) are
  offsets into its `pages[].text`. Reprocessing writes a new row under a new run.

- **ADR-26 (v0.4) Local PostgreSQL 16 via Docker Compose.** One `docker-compose.yml` with a single service (`postgres:16`), host port bound to `127.0.0.1` only, a named volume, a healthcheck, credentials from an uncommitted `.env` (`.env.example` committed). *Why:* reproducible, no native install, matches the "no extra infrastructure" principle (Postgres is the only service). *Alternatives:* native Windows install (works, but version drift and harder to reset); SQLite (rejected: CLAUDE.md §7 requires PostgreSQL). *Trade-offs:* requires Docker Desktop running — checked 2026-12-03: CLI 29.6.1 / Compose v5.2.0 installed, **daemon not running**; the M0 environment check reports this (M0-AC7). Data is synthetic only, so the volume is disposable.

## 6. Test database

Separate `healthcare_test` database in the same container; each test session runs migrations on it, each test uses a
transaction rolled back at the end. A test asserts `alembic upgrade head` → `downgrade base` → `upgrade head` works.

## 7. Local database service (v0.4)

`docker compose up -d postgres` starts PostgreSQL 16 on `127.0.0.1:5434` (host port from `POSTGRES_PORT`; 5432/5433 are used by other local projects on this machine); two databases are created on first start: the dev database and `healthcare_test` (§6). Credentials come from `.env` (never committed). `docker compose down -v` resets everything. Migrations are applied with Alembic by the app/test setup, not by container init scripts, so the schema has a single source of truth (ADR-26).

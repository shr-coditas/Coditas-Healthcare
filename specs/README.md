# Specifications — Healthcare Document Intelligence Harness

**Status of this folder: DRAFT v0.11 — M0 (foundations) is implemented; M1 complete (implemented, automated checks green, manually verified by you 2026-12-03); M2 implemented and automated checks green, awaiting your manual walk-through (you will do it later; extraction deadline now 120 s, D16); M2b (dashboard shell and document detail, D17) is built and automated checks are green, awaiting your manual walk-through (`docs/manual-tests/m2b.md`); M3 onward has not started.**

**Before M3:** the dashboard shell is now specified as **M2b** (see [06](06-milestones.md)); the cloud free-tier storage discussion stays **parked** until M2b is done ("Decision gate after M2" block in 06; nothing about storage is specified yet).

These documents are the source of truth (CLAUDE.md §10). Code follows specs; if code and spec disagree, the spec is
fixed first (with your approval), then the code.

## Index

| # | Document | What it answers |
|---|----------|-----------------|
| 00 | [requirements-analysis](00-requirements-analysis.md) | What is ambiguous or in tension in CLAUDE.md? What defaults do I propose? |
| 01 | [scope-and-architecture](01-scope-and-architecture.md) | What is in the MVP, how is it built, and why (decisions + alternatives)? |
| 02 | [risks](02-risks.md) | What can go wrong technically and in healthcare terms, and how do we mitigate it? |
| 03 | [database-design](03-database-design.md) | PostgreSQL tables, constraints, and what we deliberately do *not* store |
| 04 | [harness-concepts](04-harness-concepts.md) | Which harness concepts we build now vs. defer, and the bounded agent design |
| 05 | [extraction-schema-and-validation](05-extraction-schema-and-validation.md) | The lab-report JSON schema and the deterministic validation rules |
| 06 | [milestones](06-milestones.md) | Small vertical-slice milestones with acceptance criteria and tests |
| 07 | [testing-and-evaluation](07-testing-and-evaluation.md) | Test strategy, synthetic dataset, accuracy metrics, PHI canary tests |
| 08 | [observability-and-trace](08-observability-and-trace.md) | The execution-trace structure: events, tool calls, durations, errors, retries, model usage |

| 09 | [change-traceability](09-change-traceability.md) | Each requested change → spec, ADR, acceptance criteria; what was asked vs. what I chose |

Evidence and selection records live in `docs/experiments/` (ADR-19 Job Object probe; LLM model selection).

Read in order 00 → 01 → 06 for the shortest path; 02–05, 07, 08 and 09 are reference.

## Change log

**v0.11, M2b dashboard shell specified (D17 in [09](09-change-traceability.md))**
- **06:** new "M2b — Dashboard Shell and Document Detail" section (scope, AC1 to AC9, design notes, PHI note), based on your reference mock-up; sidebar option A (Overview, Documents, six disabled "Coming in Mx" items); `react-router` as the only new dependency; the document preview loads the original only after a click, through the existing audited endpoint (no backend change). M1-AC6 annotated; the "Decision gate after M2" text updated (UI is item 1, storage stays parked).
- **Choices for you to review** are listed in D17 (click-to-load preview, ring thresholds, removal of the inline run-details row, and others).
- **Versions:** 06, 09 and this README now `v0.11`; the rest are unchanged.

**v0.10, M2 as built (D16 in [09](09-change-traceability.md))**
- **06 M2:** "As built" block: delivered parts, automated evidence, measured limits, choices made where the spec was silent, findings. Tesseract installed. Limits report: [`docs/experiments/limits-validation.md`](../docs/experiments/limits-validation.md).
- **Decided by you:** `extraction_deadline_s` raised from 60 s to 120 s (measured, D16). The list of silent choices in D16 is for your review.
- **Versions:** 06, 09 and this README now `v0.10`; the rest are unchanged.

**v0.9, M2 start — detailed design (D15 in [09](09-change-traceability.md))**
- **03:** `processing_runs.extraction_summary` (jsonb, metadata only, never text). **06 M2:** new "M2 detailed design" block: supervisor thread and claiming, worker result contract (no text field), settings and initial defaults, trace stage event, `GET /runs/{id}` and `/events`, dashboard polling and detail. Choices for you to review are listed in D15.
- **Versions:** 03, 06, 09 and this README now `v0.9`; the other files are unchanged.

**v0.8, M1 steps 5–6 as built (D13 in [09](09-change-traceability.md))**
- **06 M1:** new "As built in steps 5–6" block: request-logging middleware (one allowlisted JSON line per request, route template `{document_id}`), safe-logger changes (`path` removed from the allowed fields, `uvicorn.access` disabled), the dashboard upload form and document list (AC7), and the open limits (flaky AC10 test, non-JSON 500).
- **Versions:** 01, 03, 06, 09 and this README now `v0.8`; 00 stays v0.4; 02, 04, 05, 07, 08 stay v0.5 (unchanged).

**v0.7, M1 step 4 as built (D12 in [09](09-change-traceability.md))**
- **06 M1:** `empty_file` also covers a missing `file` part or non-multipart body; the 503 audit detail carries `worker_code`; new "As built in step 4" block (streaming receiver, atomic order, response shapes, audit values, `config_snapshot`, `storage_dir`, `python-multipart >= 0.0.34`, known gap: no catch-all JSON 500). **03** audit values; **01** ADR-06 as built.
- **Versions:** 01, 03, 06, 09 and this README now `v0.7`; 00 stays v0.4; 02, 04, 05, 07, 08 stay v0.5 (unchanged).

**v0.6, M1 start — intake rules made exact (D11 in [09](09-change-traceability.md))**
- **06 M1:** new "M1 intake rules" subsection — limits, typed codes with HTTP status (`413`/`415`/`422`/`503`), type detection, the nine-step PDF damage-detection order with the probe evidence behind each signal (`is_repaired` alone misses corrupt content streams and corrupt embedded image data), the four-layer image-bomb handling (header pixels first, Pillow's guard tightened, multi-frame rejected, full decode), and the stated limits of both. `%PDF-` required at byte zero (deliberate restriction). M1 scope adds `GET /documents/{id}/original`, the request-logging middleware and generated-only labels; AC2/AC3/AC6/AC9 reworded.
- **01:** PyMuPDF pinned to the 1.27.2 line (2.x pulls in numpy, onnxruntime, networkx and more). **03:** `documents.label` is generated only.
- **Versions:** 01, 03, 06, 09 and this README now `v0.6`; 00 stays v0.4; 02, 04, 05, 07, 08 stay v0.5 (unchanged).

**v0.5, before M1 — schema and trace simplification (D10 in [09](09-change-traceability.md))**
- **Database (03):** 9 tables / ~75 columns → **7 tables / 55 columns**. `document_pages` + `redaction_records` → one `redactions` row per run (pages as jsonb, `line_ocr` per-line OCR mean, no `min_conf`); **no redaction offsets or lengths stored** (ADR-27); `field_corrections` folded into `reviews.corrections` (several reviews per result, latest wins, no free-text note, final result computed); run rollup counters removed; `documents` and `processing_runs` trimmed. ADR-12 revised.
- **Trace (08):** trace schema 2 — one `stage` event per stage with seq reserved at start; `agent_events` 28 → 14 columns; typed `detail` (`tool_name`, `failed_rules`, `engine`); `warned` outcome; provider/model/prices from `config_snapshot`; totals and cost computed. ADR-18 revised; OBS-AC12 new.
- **Validation (05):** readable rule codes (V-* ids kept as references); one finding shape `{rule, severity, row, test, field}` with `row`/`test` null for report-level findings; schema-invalid drafts stored as `invalid_output`.
- **Milestones (06):** M1-AC7 shows rejections on the upload form only; M4-AC18 new; M2–M7 criteria aligned. **01** ADR-25 check codes and in-memory spans; **02** R-12; **04**, **07** references.
- **Versions:** 01–09 now `v0.5`; 00 unchanged (v0.4).

**v0.4, M0 start** — 01 §5: DB access style decided (**synchronous** SQLAlchemy 2 + psycopg 3, plain `def` routes, one session per request); dependencies `pydantic-settings` and `httpx` (dev/test) added with justification. No other spec change.

**v0.4, round 4** (decisions applied; full mapping D1–D9 in [09](09-change-traceability.md))
- **LLM provider (D1):** Groq `openai/gpt-oss-20b`, free, one module, no abstraction; paper evaluation in `docs/experiments/llm-model-selection.md`, conditional on a live spike. Structured output (M4) and tools (M5) are used separately; LLM-facing all-required schema (05 §2.4). ADR-07, M4-AC16.
- **PHI redaction in the worker (D2):** parse, OCR, header dates, Presidio and residual scan run in the supervised child worker; supervisor verifies the result (ADR-25) and everything fails closed with zero LLM requests. ADR-19 rewritten (trade-offs, alternatives A/B/C), ADR-25 new, R-37/R-38. M3-AC5/6 rewritten, M3-AC16–19.
- **Limits (D3):** 60 s / 20 s / 1 GB kept as *initial configurable* limits, validated by M2-AC10 / M3-AC10.
- **Q22 (D4)** kept. **Q2 (D5)** Docker Compose + PostgreSQL 16 (ADR-26, M0-AC7). **Q3 (D6)** Tesseract only (ADR-22, M2-AC11). **Q18 (D7)** `en_core_web_sm` first, benchmark vs `lg` (M3-AC10).
- **OCR quality (D8):** per-line OCR confidence kept as an engine measurement (ADR-23, `line_ocr_confidence` — renamed `line_ocr` in v0.5, V-O1, M6-AC7).
- **Severity (D9):** critical (stop/reject) vs warning; only V-N3 and date ambiguity mark fields uncertain (05 §3.1, ADR-24, M4-AC17).
- **Environment findings (2026-12-03):** Docker daemon not running; Tesseract not installed.
- **Versions:** all files now `Spec version: v0.4`; all remain **Draft**.

**v0.3, round 3** (refinements; full mapping in [09](09-change-traceability.md))
- **One provider, no abstraction layer:** OpenRouter · `deepseek/deepseek-v3.2` · DeepInfra selected (not free; evidence in
  `docs/experiments/llm-model-selection.md`); deviation from CLAUDE.md §6 recorded, CLAUDE.md untouched (ADR-07).
- **Process roles clarified:** FastAPI / supervisor / processing worker (01 §2.1, ADR-03, Q11).
- **ADR-19 expanded and evidenced:** worker assignment before work, child-process limit, tree kill, memory failures,
  unexpected exits, portability limits; probe + results in `docs/experiments/`.
- **NeMo comparison:** application-level checks active in every arm; NeMo-only = LLM-interaction guardrails only (M5b-AC11).
- **Ambiguous dates** never silently interpreted (05 §2.3, ADR-21); **missing numeric never zero, printed form preserved**
  (05 §2.2, ADR-20).
- **Versions:** all files carried `Spec version: v0.3` at that point (superseded by v0.4 above).

**v0.3** (review round 2)
1. **Hard timeouts** — ADR-19 (01): PDF parsing/OCR run in a killable worker with Windows Job Object tree-kill and
   memory cap; verified by a probe on this machine; built in M1, reused in M2 (M1-AC8, M2-AC6).
2. **Free/low-cost DeepSeek via Groq/OpenRouter** — Q1; *(refined in round 3: single provider, OpenRouter · deepseek-v3.2 ·
   DeepInfra, no provider abstraction)*; risks (rate limits, data terms, model churn) in 04 §3, R-16, R-33; confirmed in an M4 spike.
3. **Own repository** — `git init -b main` + `.gitignore` done inside the project; no commit yet (Q17 resolved).
4. **Value-case handling** — schema `value{raw,kind,comparator,numeric}`, defined en-US locale rule, nine documented
   cases, rules V-N3/V-M1/V-S2, test M4-AC13 (05 §2.2).
5. **NeMo Guardrails is now the primary LLM-guardrail framework** (ADR-16 rewritten, 04 §5, M5b): built-ins first,
   custom actions only when needed, no parallel regex framework; deterministic boundaries (file validation, PHI
   verification, limits, schema validation) stay outside it; three-arm comparison kept.
6. **Date provenance** — dates extracted before redaction, returned with source metadata, redacted evidence only,
   LLM never involved (ADR-09, 05 §2.1, M3-AC13/14, M4-AC12).

**v0.2** (review round 1)
1. **Model confidence removed completely** — no `confidence_hint`, no detector score column, no confidence in metrics/UI
   (05, 03, 01 ADR-08, 07). OCR word confidence is kept: it is an engine measurement used only by V-O1. *Say if you want it removed too.*
2. **NeMo Guardrails** — new milestone M5b, ADR-16, optional dependency, three-arm comparison (04 §5, 06). *(Upgraded to primary framework in v0.3.)*
3. **Presidio is the primary PHI detector** — ADR-04 rewritten; regex survives only as custom Presidio recognizers
   (01, 06 M3, 02 R-08/R-09/R-31, 00 Q18).
4. **Execution trace defined** — new spec 08; `agent_events` redesigned (03); acceptance criteria OBS-AC1–10.
5. **Extraction provenance** — schema v1.1: every field has page + redacted snippet + harness-computed spans
   (05 §2.1, ADR-17, rules V-G1–G7, M4-AC10–12).

New decisions needing you: **Q18** (spaCy model), **Q19** (NeMo time-box), **Q20** (header-date provenance shows a placeholder).

## How each milestone will run (SDD loop)

1. **Spec**: milestone section in `06-milestones.md` (and any affected spec) is reviewed/approved by you.
2. **Tests first**: acceptance criteria (`M<n>-AC<k>`) become named tests.
3. **Implement** the smallest thing that passes.
4. **Verify**: automated tests + manual walk-through in the dashboard, which I will script for you.
5. **Document**: update specs/README/ADRs; record any deviation.
6. **You approve** before the next milestone starts. Only one milestone is in flight at a time.

## Conventions

- IDs: acceptance criteria `M2-AC3`, validation rules `V-G1`, risks `R-07`, decisions `ADR-05`, questions `Q3`.
- Spec status values: `Draft` → `Approved` → `Implemented`. Everything is `Draft` today.
- Anything marked **[DECISION NEEDED]** blocks the milestone it names.
- Synthetic data only. No real patient data enters this repository, ever.
- Not a HIPAA-compliance claim. Compliance needs separate professional assessment (CLAUDE.md §4).

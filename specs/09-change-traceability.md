# 09 — Change Traceability (v0.4)

Status: Draft · Spec version: v0.11. Purpose: show, for each requested change, **exactly what was asked**, where it lives in
the specs, which ADR records it, and which acceptance criteria prove it — and separate what you **explicitly asked for**
from what I **chose** (so nothing inferred is presented as a requirement).

Legend — **Asked** = your words. **Chosen** = my decision to make it concrete; needs your confirmation (§3).

## 1. The six requested changes (v0.3, review round 2)

### C1 — Investigate hard processing timeouts for PDF parsing and OCR
| Item | Mapping |
|------|---------|
| **Asked** | "investigate how to enforce hard processing timeouts for PDF parsing and OCR" |
| Specs | 01 ADR-19 (mechanism), 01 §2.1 (who enforces), 00 Q9 + Q21, 02 R-18, R-19, R-35, 07 §1 (isolation tests), 08 §3 (worker error codes) |
| ADR | **ADR-19** (revised v0.3, **revised again v0.4** — see §3 D2/D3); related **ADR-03** |
| Acceptance criteria | **M1-AC8** (hard timeout, orphan child, memory, crash), **M1-AC9** (roles), **M1-AC10** (Job Object contract), **M2-AC6** (real parsers/OCR on pathological input), OBS-AC7 |
| Evidence | `docs/experiments/adr-19-windows-job-object-probe.md` + `adr-19-probe/job_object_probe.py` |
| **Chosen** | Job Object over alternatives; defaults 60 s/document, 20 s/OCR page, 1 GB job memory, `ActiveProcessLimit` 3 — **v0.4: kept as *initial configurable limits* to be validated with real workloads (M2-AC10, M3-AC10)** |

### C2 — Use a free/low-cost model (Groq or OpenRouter, "mostly deepseek"); refined in round 3 to one provider, no abstraction; **superseded in v0.4 by D1 (Groq `gpt-oss-20b`)**
| Item | Mapping |
|------|---------|
| **Asked** | Round 2: "free model from groq or openrouter (mostly going for deepseek)". Round 3: one free/low-cost provider; one specific model chosen on availability, tool-calling/structured-output support and acceptable data terms; integrate directly into the extraction component, **no provider-abstraction layer**, modular for a future refactor, **no multi-provider support in the MVP**; synthetic documents only |
| Specs | 00 Q1, 01 ADR-07 + dependency table + layout (`agent/llm_client.py`), 04 §3 "LLM integration", 02 R-16, R-33, 06 M4 scope + dependencies, 07 canary technique, 08 `llm_call` fields |
| ADR | **ADR-07** (revised v0.3, user-directed) |
| Acceptance criteria | **M4-AC5** (no PHI in LLM requests), **M4-AC7** (modular, not multi-provider), **M4-AC8** (live smoke), **M4-AC14** (429 / reasoning text), **M6-AC3** (models compared by config on the same provider), OBS-AC4 |
| Evidence | `docs/experiments/llm-model-selection.md` |
| **Chosen** | *(v0.3, now superseded)* OpenRouter · `deepseek/deepseek-v3.2` · upstream DeepInfra, with Groq as fallback. **v0.4: reversed at your direction (free provider first) — see D1.** The recorded **deviation from CLAUDE.md §6** stands |

### C3 — The project has its own repository
| Item | Mapping |
|------|---------|
| **Asked** | "this project is supposed to have its own repository" |
| Specs | 00 Q17, 02 R-26, 06 M0 scope; file `.gitignore` |
| ADR | none — operational decision recorded as **Q17** (resolved) |
| Acceptance criteria | **M0-AC6** |
| **Chosen** | `git init -b main` performed; ignore rules; no commit made; remote undecided |

### C4 — Schema must explicitly handle nine document-value cases
| Item | Mapping |
|------|---------|
| **Asked** | The table: `13.5`, `< 0.5`, `> 100`, `Negative`, `Not detected`, empty value, `13,5`, `13.5 H`, `13.5 mg/dL` with the stated expected behaviours (preserve numeric / operator / qualitative; empty ⇒ missing; `13,5` not silently interpreted without a defined locale rule; preserve flag; preserve unit) |
| Specs | 05 §2 (schema `value{…}`), **05 §2.2** (nine-case table + locale rule), rules V-N1–V-N4, V-M1, V-S2, V-G2; 07 §3 dataset dimensions; 02 R-34 |
| ADR | **ADR-20** (05) |
| Acceptance criteria | **M4-AC13** (nine cases), **M4-AC15** (missing never zero; printed form preserved) |
| **Chosen** | The en-US locale rule itself; `N/A`/`--` preserved as qualitative; `unparsed` kind; unicode `≤`→`<=` mapping |

### C5 — NeMo Guardrails as the primary LLM-interaction guardrail framework
| Item | Mapping |
|------|---------|
| **Asked** | Primary framework for LLM-interaction guardrails; built-ins wherever suitable; custom Python actions only for application-specific behaviour; no separate regex guardrail framework; essential file validation, PHI redaction verification, execution limits and output schema validation stay in their own components; NeMo not a prerequisite for deterministic boundaries; compare NeMo vs hooks vs combined (M5b). Round 3: keep the three-way comparison, keep application-level security checks active in every experiment, NeMo-only refers only to LLM-interaction guardrails |
| Specs | **04 §5** (decision, boundary table, comparison), 01 dependency table, 00 Q19, 02 R-29, R-30, 05 V-I1, 08 `guardrail` event, 07 §1 |
| ADR | **ADR-16** (rewritten v0.3) |
| Acceptance criteria | **M5b-AC1–AC11** — notably **AC3** (no parallel framework), **AC4** (boundaries independent of NeMo), **AC5** (three-arm comparison), **AC11** (application checks active in every arm; NeMo-only = LLM-interaction only); OBS-AC9 |
| **Chosen** | "Hooks only" baseline heuristic placed under `eval/`; `none` engine mode for the independence test only; 1–2-day time-box |

### C6 — Date provenance
| Item | Mapping |
|------|---------|
| **Asked** | Extract dates locally before redaction; the extraction function returns the date and source metadata together; store redacted evidence, not the original unredacted source line; never ask the LLM to generate provenance for locally extracted dates |
| Specs | **05 §2.1** (header-dates steps 1–4), 01 stage table (3b, 4) + **ADR-09**, 00 Q4 + Q20, 05 ADR-17, 03 (`result_json` provenance) |
| ADR | **ADR-09** (revised v0.3), **ADR-17** |
| Acceptance criteria | **M3-AC13**, **M3-AC14**, **M4-AC12**, M4-AC10 |
| **Chosen** | The `HeaderDate` field names; storing the printed date text (`raw`) alongside the value |

## 2. Round-3 refinements and where they landed

| # | Request (round 3) | Specs | ADR | Acceptance criteria |
|---|-------------------|-------|-----|---------------------|
| R3-1 | One provider, one model, direct integration; synthetic only | see C2 | ADR-07 | M4-AC5/AC7/AC8/AC14 |
| R3-2 | Resolve Q11 vs ADR-19: describe FastAPI, supervisor, processing worker | 00 Q11, **01 §2.1**, 01 ADR-03 | ADR-03, ADR-19 | M1-AC9 |
| R3-3 | Job Objects: assignment before processing, child-process restrictions, tree termination, memory failures, unexpected exits, portability limits (no extra abstractions) | **01 ADR-19** (lifecycle, limits table, classification, portability) | ADR-19 | M1-AC8, M1-AC10 |
| R3-4 | NeMo: keep three-way comparison; app-level checks active in every experiment; NeMo-only = LLM-interaction guardrails only | 04 §5 "Comparison" | ADR-16 | M5b-AC11 |
| R3-5 | Ambiguous dates are never silently interpreted | **05 §2.3**, V-D3, 00 Q22, 02 R-36 | **ADR-21** | **M3-AC15** |
| R3-6 | Missing numeric never zero; preserve printed form | **05 §2.2** (two guarantees), V-N4, V-G2 | ADR-20 | M4-AC15 |
| R3-7 | Version consistency (v0.2 → v0.3) | `Status:` line of every spec file + README | — | Checked by grep (see §4) |
| R3-8 | Change traceability | this file | — | — |
| R3-9 | ADR-19 evidence for the Job Object experiment | `docs/experiments/adr-19-windows-job-object-probe.md`, probe script | ADR-19 | M1-AC8, M2-AC6 |

## 3. Round-4 decisions (v0.4) — nine requested changes

Each row: what you **asked**, where it landed, the ADR, and the acceptance criteria that prove it. "Chosen" = detail I added that you did not state.

### D1 — LLM provider: free first; evaluate Groq `gpt-oss-20b`; no provider abstraction
| Item | Mapping |
|------|---------|
| **Asked** | "My preference is a free provider… First evaluate Groq's `gpt-oss-20b` against the required extraction, structured-output, and tool-calling capabilities. Do not introduce a provider abstraction." |
| Specs | 00 Q1; 01 ADR-07, dependency table (Groq client row), layout; 04 §3 "LLM integration" + failure matrix; 05 §2.4 (LLM-facing schema); 02 R-16, R-33, R-39; 06 M4 scope + dependencies, M5 scope, M6; 07 cost row; 08 `llm_call` fields |
| ADR | **ADR-07** (revised v0.4) |
| Acceptance criteria | **M4-AC16** (capability evaluation recorded; failed capability stops and returns to you), **M4-AC7** (no abstraction), **M4-AC8** (live smoke, structured only), **M4-AC14** (429/pacer/reasoning), **M5-AC10** (tools-only protocol), M6-AC3 |
| Evidence | `docs/experiments/llm-model-selection.md` (paper evaluation: **pass on paper**, conditional on live spike) |
| **Chosen** | Structured output for M4, tools for M5 (they cannot be combined on Groq); separate all-required LLM-facing schema; client-side pacer; reasoning excluded; SDK-vs-`httpx` decided in the spike; the live spike needs a free key and is **not yet run** |

### D2 — PHI redaction moves into the supervised child worker; supervisor verifies; fail closed
| Item | Mapping |
|------|---------|
| **Asked** | PDF parsing, OCR, PHI detection and redaction inside the supervised child worker with no DB/network access; supervisor must receive a **successful, verifiable redaction result before any LLM request**; worker failure, timeout, malformed results or failed verification **fail closed**; document trade-offs; update ADR-19 and ACs |
| Specs | 00 Q11; 01 §2.1 (rewritten), stage table (3, 3b, 4, 5 in worker; new 5b), trust-boundary text, ADR-03, ADR-04, ADR-05, ADR-09, **ADR-19** (contents, trade-off table, alternatives A/B/C), **ADR-25** (contract + fail-closed table); 03 `current_stage`, error codes; 04 failure matrix + loop input check; 05 §2.1 header-date steps; 02 R-35, **R-37, R-38**; 07 §2; 08 §2, error codes, `verification` stage |
| ADR | **ADR-19** (v0.4), **ADR-25** (new), ADR-03/04/05/09 (revised) |
| Acceptance criteria | **M3-AC5, M3-AC6** (rewritten), **M3-AC16** (redaction only in worker), **M3-AC17** (fail-closed matrix, zero LLM requests), **M3-AC18** (verification contract / tampering), **M3-AC19** (worker contents), M1-AC9/AC10 (no DB/network *granted*), OBS-AC11 |
| **Chosen** | One worker for parse+OCR+redact (alternative A); the eight verification checks; honest limit — verification proves integrity, **not completeness**; "no DB/network" is *none granted* (Job Objects do not block sockets) — **not OS-enforced**; M2 returns metadata only because redaction does not exist yet |

### D3 — Timeouts: keep 60 s / 20 s / 1 GB as initial configurable limits
| Item | Mapping |
|------|---------|
| **Asked** | Retain 60 s per document, 20 s per OCR page, 1 GB worker memory as initial configurable limits subject to validation with real parser workloads |
| Specs | 00 Q9; 01 ADR-19 limits table ("initial, configurable"); 02 R-35, R-38; 07 §4 "Limits validation" |
| ADR | ADR-19 |
| Acceptance criteria | **M2-AC10** (limits validated on real workloads; report), **M3-AC10** (spaCy load/memory vs limits), M6-AC8 |
| **Chosen** | The 60 s now also covers model load + redaction + residual scan; a limit may be changed only with the measurement recorded in the spec |

### D4 — Q22: never assume US date ordering
| Item | Mapping |
|------|---------|
| **Asked** | Keep the current decision; do not assume US date ordering when a date is ambiguous |
| Specs | 00 Q22; 05 §2.3 ("Decision kept"), V-D3; 01 ADR-09 |
| ADR | **ADR-21** (unchanged) |
| Acceptance criteria | **M3-AC15** (unchanged) |
| **Chosen** | Nothing new — open-question wording removed |

### D5 — Q2: Docker Compose with PostgreSQL 16
| Item | Mapping |
|------|---------|
| **Asked** | Select Docker Compose with PostgreSQL 16 |
| Specs | 00 Q2; 03 §5 (ADR-26), §7; 01 layout (`docker-compose.yml`); 06 M0 scope |
| ADR | **ADR-26** (new, in 03) |
| Acceptance criteria | **M0-AC7** (compose service, loopback binding, secrets, test DB, daemon-down message) |
| **Chosen** | Loopback-only binding, named volume, `.env` credentials, separate `healthcare_test` DB; environment finding: Docker daemon **not running** on 2026-12-03 |

### D6 — Q3: Tesseract is the only OCR engine
| Item | Mapping |
|------|---------|
| **Asked** | Tesseract as the initial OCR engine; no multiple OCR providers in the MVP |
| Specs | 00 Q3; 01 dependency table, **ADR-22**; 06 M2 scope |
| ADR | **ADR-22** (new) |
| Acceptance criteria | **M2-AC11** (install checked, typed `ocr_unavailable`), M2-AC2, M2-AC6 |
| **Chosen** | One `ocr_page()` function, no interface; `TESSERACT_CMD`; version recorded; environment finding: Tesseract **not installed** |

### D7 — Q18: `en_core_web_sm` first, benchmark against `en_core_web_lg`
| Item | Mapping |
|------|---------|
| **Asked** | Start with `en_core_web_sm`; benchmark against `en_core_web_lg` on the synthetic PHI evaluation corpus; select by measured detection quality and resource usage |
| Specs | 00 Q18; 01 ADR-04, dependency table; 06 M3 scope; 07 §4 "spaCy model comparison"; 02 R-31, R-38 |
| ADR | ADR-04 (revised v0.4) |
| Acceptance criteria | **M3-AC10** (benchmark report incl. load time, per-page time, peak memory; selection by rule) |
| **Chosen** | The selection rule (recall gating → lower over-redaction → smaller/faster; reject a model that exceeds worker limits) — **please confirm** |

### D8 — OCR confidence retained for review/evaluation; not LLM confidence
| Item | Mapping |
|------|---------|
| **Asked** | Retain OCR word confidence for review and evaluation; do not interpret it as LLM confidence |
| Specs | 05 §2.1 (`ocr` object), V-O1, **ADR-23**; 03 `document_pages.line_ocr_confidence`; 07 §4 "OCR quality vs error"; 08 `stage_finished`; 06 M4-AC11 wording |
| ADR | **ADR-23** (new) |
| Acceptance criteria | **M4-AC11** (grep allows only `ocr_`-prefixed names; none in LLM-facing schema/prompt), **M6-AC7** (quality-vs-error), M2-AC2 |
| **Chosen** | Per-line aggregates (mean/min) rather than per-word storage; UI label "OCR quality (engine measurement)"; V-O1 warns only |

### D9 — Validation severity: critical (stop/reject) vs warning; only defined rules mark uncertain
| Item | Mapping |
|------|---------|
| **Asked** | Do not automatically mark every field uncertain. Critical failures stop or reject processing, warnings flag for review, only explicitly defined rules mark fields uncertain |
| Specs | **05 §3 intro, §3.1 (classification table), §4**; 04 failure matrix (auto-uncertain removed); 06 M4, M7-AC2 |
| ADR | **ADR-24** (new) |
| Acceptance criteria | **M4-AC17** (every rule's severity/effect tested; only V-N3 + date ambiguity set `uncertain`), M7-AC2 |
| **Chosen** | The split of "critical" into **stop** (V-S1 after retries, V-P1, budget breach) vs **reject** (grounding, value parsing, V-S2, V-R1, V-C1) and which rules are which — **please confirm the classification** |

### D10 (v0.5) — Simplify the database schema and trace before M1
| Item | Mapping |
|------|---------|
| **Asked** | "Why do we need `document_pages` when we already have `documents`? … why `start_char` and `end_char` in the redaction records? … do we really need this much? can it be normalized? … We are not doing a production-level MVP." Then, in discussion: redacted pages as jsonb on one row per run; several reviews per result, latest wins; rejections shown on the upload form only; aggressive `agent_events` trim; `row`/`test` nullable with `field` naming what failed; guardrail `detail = {"engine"}` plus a `warned` outcome; keep `line_ocr`, drop `min_conf`; reserve the stage's seq at start and insert the row at the end; rename rules to readable codes |
| Specs | **03** (rewritten: 7 tables / 55 columns; ADR-12 revised; ADR-27 new); **08** (rewritten: trace schema 2, one `stage` event with seq reservation, 14 columns, typed `detail`, computed totals, OBS-AC1–AC12); **05** (readable rule codes, finding format `{rule, severity, row, test, field}`, `invalid_output` draft storage, `ocr` object definition, ADR-23 storage, corrections); **06** (M1-AC7, M2 scope/AC9, M3 scope, M4 scope/AC4/AC9/AC10/AC14/AC17, new M4-AC18, M5 scope/AC2/AC8, M5b scope/AC7/AC9, M7 scope/AC1/AC4/AC6); **01** (stage 4, ADR-05, ADR-25 message + check codes); **04** (`check_extraction` output, cost, LLM-backed rails); **02** R-12; **07** canary targets, correction-rate source |
| ADR | **ADR-12** (revised), **ADR-18** (revised), **ADR-27** (new — no redaction offsets in the DB), ADR-23 (storage location, `min_conf` dropped), ADR-25 (check codes) |
| Acceptance criteria | **M1-AC7**, **M4-AC4**, **M4-AC9**, **M4-AC18** (new), **M7-AC1**, **M7-AC4**, **OBS-AC1/2/4/5/6/9/11**, **OBS-AC12** (new) |
| **Chosen** | Table and column names (`redactions`, `pages`, `line_ocr`, `corrections`); the readable code for each V-* rule (V-* ids stay as spec/test references); ADR-25 check codes; `invalid_output` stores the last JSON-parseable draft (no row if nothing parsed); the final reviewed result is computed by `apply_corrections`, not stored; no reviewer free-text note (removes the need for Presidio in the API process; R-12 residual risk stated); corrections carry no new provenance; LLM-backed rails recorded as `llm_call` events beside the `guardrail` decision; provider/model/price version/trace schema version moved into `config_snapshot`; cost computed at report time; recognizer-level redaction breakdown kept only in eval reports; `audit_log` index on target; trace schema version bumped to 2 |

### D11 (v0.6) — M1 intake rules made exact
| Item | Mapping |
|------|---------|
| **Asked** | Approve P1 and P3–P8 of the M1 test plan (`docs/test-plans/m1.md`). **P3:** reject PDFs PyMuPDF reports as repaired *or structurally damaged*, and define exactly how the implementation detects this — do not assume every repair is detectable. **P2:** one code, `image_too_large`, for both the big-image and the bomb case, "but don't assume dimension checks alone solve every image bomb". **P9:** require `%PDF-` at byte zero for the MVP and document it as a deliberate compatibility restriction |
| Specs | **06 "M1 intake rules"** (limits, codes, type detection, PDF damage signals 1–9, image layers 1–5), M1 scope, AC2/AC3/AC6/AC9; **01** dependency row (PyMuPDF pin); **03** `documents.label`; `docs/test-plans/m1.md` |
| ADR | none new — intake rules are milestone-level; ADR-19 (worker, limits) and ADR-06 (originals) apply unchanged |
| Acceptance criteria | **M1-AC2, M1-AC3, M1-AC6, M1-AC9** (reworded), M1-AC8/AC10 unchanged |
| Evidence | Three probes run 2026-12-03 on PyMuPDF 1.27.2.3 / MuPDF 1.27.2 and Pillow 13: truncation and a broken `startxref` set `is_repaired`; a corrupt page content stream and corrupt JPEG data inside a PDF **do not** (they surface only as MuPDF warnings, the latter only after rendering); a missing `/Pages` tree gives 0 pages with no repair flag; Pillow warns (not errors) between 1× and 2× its pixel limit; opening an image reads only the header; `load()` misses a bad PNG chunk checksum, `verify()` catches it (and truncation) for PNG but is a no-op for JPEG (**corrected in step 3**: the first probe wrongly concluded that `verify()` misses truncation — it had never called it); oversized PNG text chunks are refused by Pillow; owner-password-only PDFs show `is_encrypted` false and `needs_pass` 0, only the trailer `/Encrypt` entry reveals them |
| **Chosen** | **Strict warning rule** (any MuPDF warning during intake rejects — may false-reject a real PDF with a harmless warning; relaxable only by a recorded allowlist). **Multi-frame images rejected** as `unsupported_type` (new rule, not requested — please veto if unwanted). **PyMuPDF pinned to 1.27.2** because 2.x brings numpy/onnxruntime/networkx and others (an environment correction: 2.2 was briefly installed in the venv, then removed). `503 intake_unavailable` for worker failure; a file without `%PDF-` at byte zero and no other known signature is `415 unsupported_type`. Page render-size cap deferred to M2 |

### D12 (v0.7) — M1 step 4 as built: choices the spec did not state
| Item | Mapping |
|------|---------|
| **Asked** | "update progress doc and spec, then start step 5", after the step 4 report listed choices 1–6 for review (no change requested to any of them) |
| Specs | **06** M1 codes table (`empty_file` also covers a missing `file` part or non-multipart body), audit detail for 503, new "As built in step 4" block; **03** `audit_log` target/detail values; **01** ADR-06 as built |
| ADR | none new |
| Acceptance criteria | none changed; M1-AC1, AC3–AC6 and the route-level AC9 items are now implemented at API level |
| **Chosen** | No `file` part or non-multipart body gives `422 empty_file` (the test plan said "422 from FastAPI"; no new code added). 503 audit detail key `worker_code`. Audit-write failure on a rejection gives `500 internal_error` (fail closed). Actor `local-user`, `target_type` `document`. `config_snapshot` = git sha + the five limits. `storage_dir` setting. `python-multipart >= 0.0.34`. Malformed id gives 404, not 422. Missing original on disk gives 500 without an audit row. Known gap: no catch-all JSON 500 handler |

### D13 (v0.8) — M1 steps 5–6 as built
| Item | Mapping |
|------|---------|
| **Asked** | "start with step 6 next without committing", then "do the step 7" (steps 5 and 6 were delegated per the M1 order of work; no requirement changed) |
| Specs | **06** new "As built in steps 5–6" block; versions only in 01 and 03 |
| ADR | none new |
| Acceptance criteria | none changed; M1-AC7 (dashboard) is implemented and tested at component level, the middleware allowlist test closes the M0 follow-up "uvicorn access log is fully redacted" |
| **Chosen** | Not requested, introduced by the implementation and to be confirmed: `uvicorn.access` disabled; `path` removed from the safe logger's allowed fields; per-field sanitisers for `method` and `route`; "request failed" logs the route template; route template named `{document_id}`; no `user-event` or drag-drop dependency (native events); `afterEach(cleanup)` added to the frontend test setup. **Then, on your instruction ("Fix it"):** the flaky AC10 test was diagnosed and fixed in the test support only (cause and evidence in 06, "Flaky AC10 test, diagnosed and fixed") |

### D14 (v0.8) — Two requirements parked until after M2
| Item | Mapping |
|------|---------|
| **Asked** | After manually verifying M1: "the UI doesn't look polished, since we might add new modules, that is not shown in that. Again the storage system. For now it's ok for local filesystem, but it increases memory consumption and we need to look for tradeoff in cloud free tiers for our learning process". Then: "just we can park this and after M2 let's discuss everything … remind me later after M2" and "add that in our specs so that it just reminds me from my specs" |
| Specs | **06** new "Decision gate after M2" block (reminder and M2 constraints only); **README** pointer. No requirement, AC, schema or ADR changed |
| ADR | none yet; ADR-06 (originals on the filesystem) will need a revision if storage changes |
| Acceptance criteria | none |
| **Chosen** | Recorded as a gate before M3, not as a milestone. M2 is told to keep original access behind `settings.originals_dir` / `storage_key` and to build its dashboard parts as separate components. The cloud free-tier facts are from web searches on 2026-12-03 and are to be rechecked |

### D15 (v0.9) — M2 detailed design and where the extraction metadata is stored
| Item | Mapping |
|------|---------|
| **Asked** | "yes, push the 4 commits and then start M2, complete M2, use subagents if you require … if you want to clarify anything then let me know". Clarified with you: the worker's metadata (page count, method per page, OCR mean) has no home in 03 before M3, so it goes in a **new nullable jsonb column `processing_runs.extraction_summary`** (your choice); Tesseract installed by me via winget on your approval |
| Specs | **03** `processing_runs.extraction_summary`; **06** "M2 detailed design" block (supervisor, worker contract, settings, trace, API, dashboard); README |
| ADR | none new; ADR-03, ADR-19, ADR-22, ADR-23 apply unchanged |
| Acceptance criteria | none changed; M2-AC1–AC11 now have a concrete contract to be built against |
| **Chosen** | Not specified before and decided by me, please review: the closed set of run error codes for M2 (adds `extraction_failed`); worker result and page warning codes; the setting names and initial defaults (`render_dpi` 300, `max_render_pixels` 25 MP, `sparse_text_min_chars` 30; the rest are the existing 60 s / 20 s / 1 GB); supervisor as a lifespan-started daemon thread claiming with `FOR UPDATE SKIP LOCKED`; the run ends `completed` with `current_stage=done` in M2 (M3 onwards extends the pipeline); the document object gains `run_id` and `current_stage`; the dashboard polls every 2 s only while a run is queued or running |

### D16 (v0.10) — M2 as built, limits measured
| Item | Mapping |
|------|---------|
| **Asked** | "complete M2, use subagents if you require"; later "yes trim the scope" (QA measurements cut to the essentials) |
| Specs | **06** "As built (v0.10, D16)" block and the Tesseract dependency line; README. 03 is unchanged (its `config_snapshot` row already lists limits and Tesseract versions) |
| ADR | none new |
| Acceptance criteria | none changed. M2-AC1 to AC11 have automated evidence (06). AC10 report: `docs/experiments/limits-validation.md` (reduced scope: no 600 dpi accuracy work, no JPEG/PNG variants beyond reference rows) |
| **Chosen** | Where the spec was silent, decided by the build agents and me; **please review:** OCR page timeout → `extraction_failed` (no distinct code); "very low resolution" = under 100 effective dpi; `render_dpi` is a ceiling; page timeout applies per Tesseract call; `/runs/{id}/events` is a bare array; `config_snapshot` keys `extraction_limits`, `trace_schema_version`, `versions.tesseract`; blank-page detection before OCR; stage log outcome in the message text (no change to the safe logger's field list) |
| **Decided by you (2026-12-03)** | `extraction_deadline_s` **60 s → 120 s** (the D3 value is changed with the measurement recorded, as D3 allows): clean 15-page scan 44 s, mildly noisy 64 to 75 s, about 105 s under full CPU load, so 60 s contradicted the allowed 15-page scans. (You first said keep 60 s, then asked for 120 s.) Code default and one test assertion updated; not yet re-run |
| Not changed | 03 schema beyond D15; the `core/logging.py` allowed-field list (adding `seq`, `event_type`, `name`, `outcome` per 08 §6 is a small change I would do only with your approval) |

### D17 (v0.11) — Dashboard shell and document detail (M2b), specified before M3
| Item | Mapping |
|------|---------|
| **Asked** | "yes for the dashboard ui refer this [mock-up image] — first do the ui then will think about the storage"; then, on the sidebar: "option A, write the spec". Earlier answers: inline audited preview, `react-router`, commit M2 first (done: `0b88e8a`, local, not pushed) |
| Specs | **06** new section "M2b — Dashboard Shell and Document Detail" (scope, M2b-AC1 to AC9, design notes, PHI note), the gate text now points to it, M1-AC6 and the diagram annotated; README; `docs/progress.md` row. 01, 03, 05, 08 unchanged |
| ADR | none new. ADR-06 (originals on the filesystem) untouched; the storage discussion stays parked (item 2 of the gate) |
| Acceptance criteria | **M2b-AC1 to AC9** (new). M1-AC6 gains a note only: the endpoint is unchanged, the UI may now call it after an explicit click |
| **Chosen** | Decided by me where you did not say, **please review:** (1) the preview is **click-to-load** ("Show original"), not shown at once as in the mock-up, so every audited view is deliberate and reloads or polling never write audit rows; (2) it uses the existing endpoint through `fetch` + object URL, so **no backend change** (and one click is one audit row); (3) OCR-card caption thresholds High ≥ 85, Medium 70 to < 85, Low < 70, and the mean is unweighted over OCR pages; (4) "Processing time" is `finished_at - started_at`; (5) no Download button and no Settings page; (6) the M2 inline "Show run details" row is removed, replaced by the detail page; (7) status pill text "System operational"; (8) the brand footer "Powered by Healthcare AI Platform" and the generic name "Clinical Documentation" from the mock-up are not used (project name and the synthetic/not-HIPAA notice stay); (9) light theme only, supported from 1024 px; (10) the sidebar milestone tags (Redaction M3, Extraction M4, Agent trace M5, Evaluation M6, Review M7, History M7) follow the current plan and will move if it does |
| Not changed | Backend, schema, API, the storage decision, the order of M3 onward |

## 4. Review-round answers and remaining open questions after v0.4
**Answered:** Groq key — you will create one (needed for the M4 spike); extra supervisor re-scan — **deferred**; single worker (alt. A) — **approved**; `en_core_web_lg` over the 1 GB cap — **rejected, cap not raised**; V-O1 — **warn only**; SDK vs `httpx` — SDK if a scripted transport can be injected into the real client, otherwise `httpx`; git — **commit locally** (no remote yet).
**Confirmed in the next round:** severity split in 05 §3.1 (stop: V-S1 after retries, V-P1, budget/limit breach; reject: V-G1/G2/G3/G5, V-N1/N2/N4, V-S2, V-R1, V-C1; warnings stay warnings; only V-N3 and date ambiguity mark fields uncertain); **spaCy model: use `en_core_web_sm`**; CLAUDE.md §3/§6 updated to remove the provider-abstraction requirement (one direct Groq integration, no base class/registry/switch); remote: you will add it later.
**Still open:** (a) _(closed)_; (b) _(closed — `en_core_web_sm` chosen; see Q18)_; (c) Groq free-tier data terms/DPA review — **deferred** until non-synthetic data is considered (R-16; edit made on your instruction); (d) _(closed — CLAUDE.md updated)_; (e) start Docker Desktop and install Tesseract before M0/M2; (f) remote repository, if any.

## 5. Decisions I made that you did not state (status after v0.4 — confirm or override)
Items 1 and 4 were **changed by your round-4 decisions** (D1, D2); items 3 and 8 are refined by D3 and D8.
1. ~~Model choice — OpenRouter + DeepSeek via DeepInfra~~ **superseded (D1): Groq `gpt-oss-20b`, free, conditional on a live spike.**
2. **Deviation from CLAUDE.md §6** — no provider abstraction (your instruction); I did **not** edit CLAUDE.md.
3. **Timeout defaults** — 60 s per document, 20 s per OCR page, 1 GB job memory, `ActiveProcessLimit` 3 (C1).
4. ~~Redaction in the supervisor~~ **superseded (D2): redaction runs in the worker; the supervisor verifies.** Validation still runs in the supervisor.
5. **Concurrency = 1** in the MVP; one worker process per document, no pool.
6. **en-US locale rule** and treating `N/A`/`--` as qualitative values, `≤`→`<=` mapping (C4).
7. **Date policy:** no numeric-date default; document-level format evidence may resolve an order and is recorded (`document_evidence`); partial/two-digit-year dates are `uncertain` (§2.3, Q22).
8. **OCR word confidence kept** (engine measurement) — **confirmed by D8**; LLM/detector confidence stays removed.
9. The `eval/`-only baseline heuristic for the NeMo "hooks only" arm (C5).
10. The `HeaderDate` field names and storing the printed date text (`raw`) (C6).
11. New IDs introduced: v0.3 — ADR-20, ADR-21, Q21, Q22, R-34, R-35, R-36, M0-AC6, M1-AC9, M1-AC10, M3-AC15, M4-AC15, M5b-AC11; **v0.4 — ADR-22, ADR-23, ADR-24, ADR-25, ADR-26, R-37, R-38, R-39, M0-AC7, M2-AC10, M2-AC11, M3-AC16–AC19, M4-AC16, M4-AC17, M5-AC10, M6-AC7, M6-AC8, OBS-AC11.**

## 6. Version-metadata check
**v0.11 (D17):** 06, 09 and the README carry `Spec version: v0.11`; the rest are unchanged (03 stays v0.9, 01 v0.8).

**v0.10 (D16):** 06, 09 and the README carry `Spec version: v0.10`; the rest are unchanged (03 stays v0.9, 01 v0.8).

**v0.9 (D15):** 03, 06, 09 and the README carry `Spec version: v0.9`; the rest are unchanged.

**v0.8 (D13):** 01, 03, 06, 09 and the README carry `Spec version: v0.8`; the rest are unchanged.

**v0.7 (D12):** 01, 03, 06, 09 and the README carry `Spec version: v0.7`; the rest are unchanged.

**v0.5 (D10):** 01, 02, 03, 04, 05, 06, 07, 08 and 09 carry `Spec version: v0.5`; 00 stays v0.4 (unchanged). 05 keeps
`schema_version` 1.1; 08's trace schema version is now **2**. New IDs in v0.5: ADR-27, M4-AC18, OBS-AC12.

*v0.4 state (history):* all spec files carried `Status: Draft · Spec version: v0.4` (05 additionally `schema_version` 1.1; 08 `trace schema version` 1).
Remaining textual mentions of "v0.2" are history annotations of when something was introduced or revised.
README header and change log read v0.4; all specs remain **Draft**. `CLAUDE.md` has no version metadata and is unchanged.

# Progress tracker

The running to-do list. Requirements and acceptance criteria are defined in `specs/06-milestones.md` (source of
truth); this file only records **status and evidence**. Updated at the end of every working step.

Status: ✅ done (evidence recorded) · ⏸ waiting on something · ⬜ not started · ❌ failed / blocked

## Milestone overview

| Milestone | Status | Notes |
|-----------|--------|-------|
| Specs v0.4 (Draft) | ✅ | Decisions D1–D9 + review answers, `specs/09-change-traceability.md` |
| **M0 Foundations** | ✅ | all ACs pass; manual dashboard check confirmed by you (2026-12-02); committed |
| Specs v0.5 (D10 simplification) | ✅ | 7 tables / 55 columns, trace schema 2, readable rule codes; committed `91b20b2` (2026-12-02) |
| **M1 Upload and intake validation** | ✅ | spec v0.8 (D12–D14). **All 7 steps done; manual walk-through done by you (2026-12-03, `docs/manual-tests/m1.md`) — your statement, not re-run by me.** Automated, re-run by me 2026-12-03 after the last change: backend **331 passed**, ruff, ruff format and mypy strict clean; frontend 47 passed, eslint clean, `npm run build` ok. Live smoke (real uvicorn + worker + test DB + temp storage, synthetic data): good PDF 202, duplicate hint, renamed text 415, empty 422, 16 pages 422, embedded file 422, 11 MB 413, no sha256/storage_key in the list, original download audited and byte-identical, static guess 404, no canary in DB or server log, no temp files left. **Flaky AC10 test fixed** (test-support change only, product code untouched): its stand-in child was started via the venv launcher stub, which starts a second process, so one child used two slots of the process limit (cause and evidence in `specs/06-milestones.md`); 30/30 scenario runs, 15/15 solo runs and 3/3 isolation-suite runs pass. Known limit: an unexpected exception inside intake returns a non-JSON 500 (dashboard shows a generic message). Steps 1–4 committed (`26a32f2`, `233f1bc`, pushed to `origin/main`); step 5–7 changes, the flaky-test fix and the parked-items gate committed locally, not pushed |
| **M2 Local text extraction** | 🟡 | spec v0.10 (D15, D16). **Implemented; automated checks re-run by me 2026-12-03: backend 695 passed, ruff, ruff format and mypy strict clean; frontend 132 passed, eslint clean, build ok.** Tesseract 5.4.0 installed (`TESSERACT_CMD` in `.env`). Real-worker QA done: timeouts and kill with no leftover processes, no canary text in DB/logs/API/storage, `ocr_unavailable` handling, end-to-end through the real supervisor, limits report `docs/experiments/limits-validation.md`. **Waiting for you:** manual walk-through (`docs/manual-tests/m2.md`; you will do it later). **Decided by you:** `extraction_deadline_s` raised 60 s → 120 s (so allowed 15-page scans fit); the default and one test assertion were changed afterwards and **not re-run** (the 695-passed figure above is from before this change). Silent-choice list in D16 is for your review. Nothing committed. **After M2, before M3: remind you of the parked UI-shell and cloud-storage discussion** (`specs/06-milestones.md` "Decision gate after M2", D14 in 09) |
| **M2b Dashboard shell and document detail** | 🟡 | spec v0.11 (D17, approved by you 2026-12-03). **Built; automated checks run by me: frontend 226 passed (18 files), eslint clean, `tsc -b` and build ok; no backend file changed.** Seen by me in Chrome against your running servers: shell, Documents, detail page, Overview, preview of the existing JPEG; DB check: page load = 0 `original_accessed` rows, one "Show original" click = exactly 1. **Not verified by me:** PDF preview, live polling in a browser, upload via the new Overview, failed-run page, red status pill, keyboard-only use. **Waiting for you:** manual walk-through `docs/manual-tests/m2b.md` (restart `npm run dev` first: new package). Two preview clicks I made left 2 `original_accessed` rows in your dev DB. Not committed. M2 itself is committed locally as `0b88e8a` (not pushed) |
| M3 PHI detection and redaction | ⬜ | blocked until M2b is done and the parked storage discussion has happened (gate in 06) |
| M4 LLM extraction + validation | ⬜ | needs `GROQ_API_KEY` in `.env` for the live spike |
| M5 Bounded agent | ⬜ | |
| M5b NeMo Guardrails comparison | ⬜ | |
| M6 Evaluation | ⬜ | |
| M7 Review, approval, history | ⬜ | |
| M8 Hardening, E2E, docs | ⬜ | |

## M0 — Foundations

| AC | Status | Evidence |
|----|--------|----------|
| M0-AC1 one command runs tests green | ✅ | `pytest` in `backend/`: 38 passed, 0 skipped (2026-12-02, Postgres up) |
| M0-AC2 upgrade → downgrade → upgrade | ✅ | `tests/integration/test_m0_ac2_migrations.py`; dev DB at `0001_baseline` |
| M0-AC3 `/health` + dashboard status | ✅ | `tests/api/test_m0_ac3_health.py` (incl. real DB); `HealthStatus.test.tsx`; proxy check `/api/health` → `database: ok`; visual check confirmed by you |
| M0-AC4 canary never in logs | ✅ | `tests/unit/test_m0_ac4_safe_logging.py` (6 tests) |
| M0-AC5 deterministic synthetic dataset | ✅ | `tests/unit/test_m0_ac5_synthetic_generator.py`; 6 docs in `backend/tests/data/synthetic/` |
| M0-AC6 repository hygiene | ✅ | `tests/unit/test_m0_ac6_repository_hygiene.py`; hook enabled via `core.hooksPath` |
| M0-AC7 Postgres 16 via Compose | ✅ | `tests/unit/test_m0_ac7_local_database_service.py` (server 16, `healthcare_test` exists, loopback only) |
| Lint / types | ✅ | ruff clean, mypy strict clean, eslint clean, `npm run build` ok |
| Manual dashboard walk-through | ✅ | http://127.0.0.1:5173 showed "Backend OK, DB OK" (confirmed by you, 2026-12-02) |

### Notes / follow-ups carried forward
- Ports: this project uses Postgres **5434** and backend **8001** (5432/5433/8000 are taken by other local projects).
- Dev database name: the local `.env` uses `healthcare-dev`, while `.env.example` and the config default use `healthcare`. `.env` is uncommitted and holds the real value; keep the two consistent when the template is next touched.
- Uvicorn's access-log line is fully redacted by the safe logger → add an allowlisted request-logging middleware in M1.
- Tesseract not installed (needed from M2). `GROQ_API_KEY` empty (needed from M4).

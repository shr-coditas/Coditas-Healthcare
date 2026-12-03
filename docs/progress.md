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
| M1 Upload and intake validation | 🔄 | spec v0.7 (step-4 choices recorded as D12). **Steps 1–4 of 7 done**, committed on branch `m1-intake`. Step 1 migration `0002_m1_intake` + models (39 schema tests); step 2 `isolation.py` + `win_job.py` (32 tests, AC8/AC10); step 3 sniff, `worker/intake.py`, `pipeline/intake.py` (86 tests); step 4 routes `POST/GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/original`, streaming receiver, atomic storage, audit rows (103 new tests; AC1–AC6 and route-level AC9 at API level). Full suite 298 passed (2026-12-03, re-run by me), ruff, ruff format and mypy strict clean, no stray processes. ⚠ **Known flaky test, not diagnosed (you chose to skip it):** `test_m1_ac10_process_limit_blocks_an_extra_child_but_allows_the_allowed_ones` failed 2 of 3 solo runs and 1 of 2 full runs earlier on 2026-12-03, then passed in the 298 run; the AC10 claim "an extra child is blocked" is not reliably verified. No manual verification done yet (you will do it when there is something solid). Next: step 5 request-logging middleware, step 6 frontend (AC7), step 7 wrap-up |
| M2 Local text extraction | ⬜ | needs Tesseract installed |
| M3 PHI detection and redaction | ⬜ | |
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

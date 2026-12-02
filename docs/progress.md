# Progress tracker

The running to-do list. Requirements and acceptance criteria are defined in `specs/06-milestones.md` (source of
truth); this file only records **status and evidence**. Updated at the end of every working step.

Status: ✅ done (evidence recorded) · ⏸ waiting on something · ⬜ not started · ❌ failed / blocked

## Milestone overview

| Milestone | Status | Notes |
|-----------|--------|-------|
| Specs v0.4 (Draft) | ✅ | Decisions D1–D9 + review answers, `specs/09-change-traceability.md` |
| **M0 Foundations** | ✅ | all ACs pass; manual dashboard check confirmed by you (2026-12-02); committed |
| M1 Upload and intake validation | ⬜ | **next**: write the M1 test plan for approval before code |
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

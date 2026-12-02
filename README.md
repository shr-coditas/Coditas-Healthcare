# Healthcare Document Intelligence Harness

A learning-oriented AI agent harness for US lab reports: upload → local text extraction/OCR → PHI redaction →
bounded LLM extraction → deterministic validation → human review. **Synthetic data only. Not HIPAA compliant.**

Specifications are the source of truth: start at [specs/README.md](specs/README.md). Current milestone: **M0 — Foundations**.

## Prerequisites

| Tool | Needed from | Notes |
|------|-------------|-------|
| Python 3.12+ | M0 | 3.13 used in development |
| Node.js LTS | M0 | dashboard |
| Docker Desktop (running) | M0 | PostgreSQL 16 via Docker Compose |
| Tesseract + English data | M2 | `winget install UB-Mannheim.TesseractOCR`; set `TESSERACT_CMD` if not on PATH |

Check everything with `python tools/env_check.py` (pass a milestone, e.g. `M2`, to require later tools).

## First-time setup

```powershell
copy .env.example .env                      # then edit .env: set a password (and later GROQ_API_KEY). Never commit it.
git config core.hooksPath .githooks         # pre-commit check: blocks .env files and non-synthetic documents
docker compose up -d postgres               # PostgreSQL 16 on 127.0.0.1:5434 (+ healthcare_test database)

cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m alembic upgrade head

cd ..\frontend
npm install
```

## Run

```powershell
# backend (from backend/)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
# dashboard (from frontend/) — open http://127.0.0.1:5173
npm run dev
```

## Test

```powershell
# backend (from backend/): unit, API, integration. Database tests skip with a message if Postgres is not running.
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app ..\tools tests
.\.venv\Scripts\python.exe -m mypy
# frontend (from frontend/)
npm test
npm run lint
```

## Synthetic dataset

`python tools/make_synthetic.py` regenerates `backend/tests/data/synthetic/` deterministically (seeded): each
document has a PDF, `.truth.json` (expected extraction), `.phi.json` (planted identifiers used as leak canaries) and
`.meta.json`. Never add real or downloaded lab reports anywhere in this repository.

## Secrets

Put secrets (database password, `GROQ_API_KEY`) only in `.env`. Do not paste them into chats, issues or commits.

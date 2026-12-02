---
name: verify-manually-skill
description: Use when the user wants to know what is built so far and how to manually / visually test it - "what can I test now", "how do I verify this milestone", "walk me through manual testing", "how are the files connected", or after finishing a milestone (CLAUDE.md §11 "manually test every milestone through the dashboard"). Produces a current-state summary, a file connection map, extras added beyond the spec, and copy-paste verification steps that can use the user's own (synthetic-only) data.
---

# Manual verification guide

Goal: give the developer an accurate, *current* picture of what exists and a concrete way to see it working by hand.
Never describe from memory or from the specs alone - **discover the state first**, because it changes every milestone.

## 0. Ground rules (from CLAUDE.md)

- **Synthetic data only.** If the user offers "my own data", ask whether it is synthetic or de-identified. Real lab
  reports / PHI must not be used. Own *synthetic* files must live under `backend/tests/data/synthetic/` (the
  pre-commit hook `tools/check_staged.py` blocks any other PDF/image from being committed).
- Never claim something works unless you ran the check or are quoting a result you just saw. Say "not verified" otherwise.
- Never print `.env` contents or secrets. Refer to variable names only.
- This skill **reports and guides**; it does not change code, specs or schemas. Findings that need a change become a suggestion.

## 1. Discover the current state (run these, in parallel where possible)

1. **Milestone**: `specs/README.md` (status line, change log) and `specs/06-milestones.md` - find the milestone currently
   being implemented and its acceptance criteria (ACs) and its **Manual:** line. Latest commits: `git log --oneline -8`; uncommitted work: `git status --short`.
1b. **Progress tracker**: read `docs/progress.md` (status + evidence per AC, pending manual checks, and "Notes /
   follow-ups carried forward" such as intentional port choices). Treat it as the user's claimed status: in the report,
   mark each claim *confirmed this session* or *differs* (e.g. test counts, lint results, pending manual checks). Its
   follow-up notes explain deliberate choices, so do not report those as drift; report only where *other* docs
   (README, `.env.example`) contradict it. Never edit it yourself: when the evidence is stale or a manual check was just
   completed, propose the exact line change and wait for approval.
2. **What exists**: list `backend/app/**` (routers in `api/`, `core/`, `db/`), `backend/app/main.py` (which routers are
   registered), `frontend/src/**`, `tools/`, `docker-compose.yml`, `backend/tests/**`, `.githooks/`.
3. **Which ACs have tests**: `grep -rn "def test_m" backend/tests` (naming is `test_m<N>_ac<K>_...`). Map AC -> test.
4. **Environment readiness** (read-only): `python tools/env_check.py` (add a milestone arg e.g. `M2` to require later tools).
   **Read the ports from the code, never assume them**: Postgres host port from `docker-compose.yml` / `.env.example`,
   dashboard port and `/api` proxy target from `frontend/vite.config.ts`, and the backend port the README tells the
   user to run uvicorn on. Use those values in every command and URL you give.
   Then check whether Docker daemon / Postgres (`docker ps`), backend and dashboard are already running on those ports
   (`curl` the health URL; the dashboard's proxied path is the best end-to-end check).
   **Identify before trusting a listener**: if something answers on an expected port, confirm it is this project's
   process (health response shape, `netstat -ano` PID -> process name). If you cannot identify it, say "unidentified
   process on port N" in the report and do not treat its responses as evidence the app works.
   **Docs vs reality check**: compare README / `.env.example` / `vite.config.ts` / `docker-compose.yml` / `config.py`
   for the same facts (ports, DB names, URLs, commands). Any mismatch goes into the report under "Added beyond the spec"
   as drift, with the exact files and values (never print secret values), and the steps you give must still work
   for the user (use the values the running code actually uses, and say which doc is stale).
   Do not start long-running servers unless the user asks; give them the commands instead.
5. **Automated baseline** (ask first if slow, otherwise run): from `backend/`: `.\.venv\Scripts\python.exe -m pytest -q`,
   from `frontend/`: `npm test -- --run`. Report pass/fail/skip counts honestly (DB tests skip if Postgres is down).

## 2. Produce the report (use exactly these sections)

1. **Where we are** - milestone, spec version, one line per AC: Done+tested / Done, no test / Not started.
2. **What you can see and test now** - a table: `Feature | How to see it | Expected result | Automated test`.
   Split into *Visual (browser)*, *API (Swagger at http://127.0.0.1:8000/docs, curl)*, *CLI/tools*, *Database*.
3. **How the files connect** - a short flow diagram in text (or `mcp__visualize__show_widget` if a diagram helps), e.g.
   `.env -> core/config.py -> db/session.py -> api/health.py -> main.py (CORS) <- frontend/src/api/health.ts <- components/HealthStatus.tsx <- App.tsx`
   (include the real ports from section 1 step 4 in the diagram).
   Rebuild this from the actual imports (`grep -rn "^from app\|^import" backend/app`), not from the example above.
   Include the request path, the config path, and the test path (tests -> what they import).
4. **Added beyond the spec** - compare the code with the milestone scope: files, dependencies (`pyproject.toml`,
   `package.json`), endpoints, config keys that the milestone text does not mention. Label each *Reasonable support* vs
   *Possible scope creep* and say whether the spec/09-traceability needs updating. Do not silently approve scope growth.
5. **Manual verification steps** - numbered, copy-paste PowerShell blocks (one command per block), each with
   "Expect: ...". Order: environment -> database -> backend -> dashboard -> negative case -> cleanup. Always include one
   **negative check** (e.g. stop the DB / backend and confirm the dashboard shows the degraded state).
6. **Using your own data** - see section 3.
7. **Suggestions** - gaps, risks, missing tests, next-milestone prep. Keep to the few that matter; flag anything touching
   PHI, logging, or scope per CLAUDE.md.

## 3. "Use my own data" guidance (adapt to the milestone)

What own data can exercise depends on what is built - state this plainly:

| Built so far | What the user can feed in |
|---|---|
| Foundations only (M0) | No upload exists yet. Own data can only go through: the synthetic generator (`python tools/make_synthetic.py <out_dir>` - change seed/patients, inspect PDF + `.truth.json` + `.phi.json`), the safe-logger canary idea (put an own fake name in a test log call and confirm it never appears), and `tools/check_staged.py` (stage a dummy PDF outside the synthetic folder and confirm the commit is blocked - then unstage it). |
| Upload/intake (M1+) | Own synthetic PDF/JPG/PNG via the dashboard; also bad files: wrong extension, empty file, corrupt PDF, oversize, renamed `.exe`. |
| Extraction/OCR (M2+) | Own synthetic scans / photos; compare text to what you see. |
| Redaction (M3+) | Own synthetic file with planted fake names/DOB/MRN; confirm none survive in the redacted output (use `.phi.json`-style canary list). |
| LLM extraction (M4+) | Needs `GROQ_API_KEY` in `.env` (never in chat); compare JSON with your expected values; try a prompt-injection sentence in the document. |
| Review UI (M7) | Edit a field, approve/reject, check history and audit trail. |

Ask the user for the file path (or have them drop it in a scratch folder) before using it; check it is synthetic.

## 4. Output style

- Plain English, concise; tables for features, code blocks only for commands.
- Mark every statement as *verified this session* or *from code/spec reading*.
- End with 2-3 concrete next actions the user could take. If a follow-up is real work (new tests, spec fix), say so but do not start it.

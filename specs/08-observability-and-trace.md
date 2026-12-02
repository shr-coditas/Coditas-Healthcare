# 08 — Observability: Execution Trace Structure

Status: Draft · Spec version: v0.4 · trace schema version: 1 (file introduced in v0.2). Implements CLAUDE.md §9. Table mapping lives in 03 (`agent_events`); the loop that
emits events is in 04.

## 1. Goals and non-goals

**Goals:** make one run fully explainable after the fact — which stages ran, which tools the agent called, what each
step cost and how long it took, what failed, what was retried, and which model/provider did the work — **without ever
storing PHI**.

**Non-goals (MVP):** distributed tracing across services (there is one process), OpenTelemetry/Jaeger/Grafana
(the shape below deliberately maps to OTel spans — trace → span → parent — so we can export later, but we add no
dependency now), metrics dashboards beyond per-run and per-eval views.

## 2. Model: one trace per run, a tree of events

- **Trace** = one `processing_run`. `trace_id` = `run_id`. Reprocessing creates a new run, hence a new trace.
- **Event** = one step. Events form a tree through `parent_seq`; `seq` is a gapless per-run counter (also the display
  order). Stored flat in `agent_events`; the API returns the flat list and the UI builds the tree.
- Hierarchy:

```
run (trace)
└─ stage            intake · text_extraction · header_dates · redaction · gate · verification · llm_extraction · validation · persist
                    (text_extraction … gate execute in the **worker** and are reported from its result; `verification` is the supervisor's ADR-25 check)
   └─ (llm_extraction only) agent_step
        ├─ guardrail      input / tool-policy / output rail decisions
        ├─ llm_call       one model request/response
        ├─ tool_call      one tool execution
        └─ validation     harness or check_extraction findings
```

A stage is written as two rows (`stage_started`, `stage_finished`, linked by `parent_seq`/`ref_seq`) so a crash leaves
a visible, unfinished stage (this is what the M8 startup sweeper detects). Every other event is a single row written
when the step **finishes**, carrying `started_at` and `duration_ms`.

## 3. Event structure

Common fields (every event):

| Field | Meaning |
|-------|---------|
| `trace_schema_version` | `"1"`; bumped on any change |
| `run_id`, `seq`, `parent_seq` | identity and tree position |
| `event_type` | `stage_started`, `stage_finished`, `llm_call`, `tool_call`, `guardrail`, `validation`, `budget_exceeded`, `error` |
| `name` | stable machine name: stage name, tool name, rail name, rule group |
| `started_at`, `duration_ms` | wall-clock timing (monotonic clock for duration) |
| `outcome` | `ok` · `error` · `rejected` (blocked by a guardrail/validator) · `skipped` |
| `error` | (incl. worker failures: `extraction_timeout`, `worker_memory_exceeded`, `worker_crashed(exit_code)`, `worker_isolation_unavailable`, `ocr_unavailable` — ADR-19 — and redaction fail-closed codes: `worker_protocol_error`, `redaction_failed`, `phi_gate_blocked`, `redaction_verification_failed` — ADR-25; none of these runs makes an LLM request) only when outcome ≠ ok: `{code, category, retryable}` — `category` ∈ `input, extraction, redaction, provider, validation, guardrail, budget, internal`. **Codes only, never exception messages** (R-10). |
| `attempt`, `retry_of_seq` | `attempt` starts at 1; a retry has `attempt ≥ 2` and `retry_of_seq` pointing at the failed event it repeats; `retry_reason` is a code (`invalid_output`, `provider_timeout`, `provider_rate_limited`, `ungrounded_rows`) |
| `detail` | per-type **allowlisted** object (below) |

Type-specific parts:

**`llm_call`** — `model_usage`:
`{provider, model, input_tokens, output_tokens, cost_usd, price_table_version, stop_reason, provider_request_id, pacer_wait_ms}`
(`provider` = the one integrated provider, `groq`; `cost_usd` is 0 on the free tier; `pacer_wait_ms` = time the client-side pacer delayed the request, R-39; reasoning text is never recorded).
`duration_ms` is the call latency. Cost = tokens × price from `config/model_prices.yaml` (you maintain the prices).
Prompt/response bodies are **not** recorded unless `TRACE_CONTENT=true` (dev + synthetic only, R-15).

**`tool_call`** — `{tool_name, permission, args_summary, result_summary}`. `args_summary` / `result_summary` are
allowlisted scalars only: `page_no`, byte/char sizes, row counts, rule ids, finding counts. Never field values, never
text. A call refused by policy has `outcome: rejected` and the rejecting rail in `detail`.

**`guardrail`** — `{rail_name, rail_kind: input|tool_policy|output, engine: harness|nemo, action: pass|block|warn,
reason_code}`. NeMo Guardrails is the primary engine (ADR-16); `engine` lets the M5b comparison separate its
decisions from the hooks-only baseline on identical runs. LLM-backed rails also carry token usage like any `llm_call`.

**`validation`** — `{rule_group, error_count, warning_count, rule_ids[]}` — ids and counts, no messages containing
values.

**`stage_finished`** (counts only): extraction → pages, method per page, OCR mean quality (`ocr_mean_confidence` is an OCR measurement, ADR-23); redaction → entities per
category, detector counts, spaCy model name, residual-scan result; gate → pass/block (worker's residual scan); verification → pass/fail + failed check number (ADR-25), never content; validation → status.

**`budget_exceeded`** — `{budget: steps|llm_calls|tokens|wall_clock, limit, observed}`.

Every event type is a Pydantic model with `extra="forbid"`. The only way to put data in a trace is to add a typed
field to the model — free-text/PHI cannot "leak in" through a stray dict (ADR-18).

## 4. Example (agent run with one repair retry; synthetic, abbreviated)

```jsonc
[
 {"seq":1,  "parent_seq":null,"event_type":"stage_started",  "name":"llm_extraction"},
 {"seq":2,  "parent_seq":1,   "event_type":"guardrail",  "name":"injection_heuristic","outcome":"ok",
            "detail":{"rail_kind":"input","engine":"harness","action":"pass"}, "duration_ms":3},
 {"seq":3,  "parent_seq":1,   "event_type":"llm_call",   "name":"extract","attempt":1,"outcome":"ok","duration_ms":2140,
            "detail":{"provider":"groq","model":"openai/gpt-oss-20b",
                      "input_tokens":1830,"output_tokens":120,"cost_usd":0.0,"price_table_version":"2026-12-01","stop_reason":"tool_use","pacer_wait_ms":0}},
 {"seq":4,  "parent_seq":1,   "event_type":"tool_call",  "name":"get_page","outcome":"ok","duration_ms":1,
            "detail":{"permission":"read","args_summary":{"page_no":1},"result_summary":{"chars":2310}}},
 {"seq":5,  "parent_seq":1,   "event_type":"llm_call",   "name":"extract","attempt":1,"outcome":"ok","duration_ms":3050,
            "detail":{"...":"..."}},
 {"seq":6,  "parent_seq":1,   "event_type":"validation", "name":"check_extraction","outcome":"rejected",
            "error":{"code":"ungrounded_rows","category":"validation","retryable":true},
            "detail":{"rule_ids":["V-G1"],"error_count":2,"warning_count":0}},
 {"seq":7,  "parent_seq":1,   "event_type":"llm_call",   "name":"extract","attempt":2,"retry_of_seq":5,
            "detail":{"retry_reason":"ungrounded_rows","...":"..."},"outcome":"ok"},
 {"seq":8,  "parent_seq":1,   "event_type":"tool_call",  "name":"submit_extraction","outcome":"ok"},
 {"seq":9,  "parent_seq":null,"event_type":"stage_finished","name":"llm_extraction","outcome":"ok","ref_seq":1}
]
```

## 5. Run-level rollups

`processing_runs` stores `prompt_tokens`, `completion_tokens`, `cost_usd`, `finished_at − started_at`, plus (added)
`llm_call_count`, `retry_count`, `guardrail_block_count`. These are **derived caches** of the events. Invariant,
enforced by a test: rollups == sums over `agent_events`. If they ever disagree, the events win.

"Extraction quality" at runtime (§9) = proxy signals computed from events/results: validation status, error/warning
counts by rule, grounding pass rate, retry count. True accuracy is offline only (07, T5). No model confidence is
involved (see 05).

## 6. Where trace data is visible

- API: `GET /runs/{id}/events` (flat list, ordered by `seq`; no PHI by construction).
- Dashboard (M2 stage timeline → M5 full timeline): stage bars with durations; per-step rows with tool, tokens, cost,
  outcome, error code, "attempt 2 of 3 (retry of #5)"; failed/rejected steps highlighted; totals header.
- Eval (M6): reads events to produce cost/latency/retry-rate and guardrail-engine comparisons.
- Logs: the safe logger emits only `{run_id, seq, event_type, name, outcome, error.code, duration_ms}` — the trace is
  the system of record, logs are a pointer to it.

## 7. Acceptance criteria and where they are built

| ID | Criterion | Milestone |
|----|-----------|-----------|
| OBS-AC1 | Stage events for every stage with durations; a killed run leaves a `stage_started` with no `stage_finished`. | M2 |
| OBS-AC2 | `seq` is gapless and strictly increasing per run; every `parent_seq` references an earlier event. | M2 |
| OBS-AC3 | Event models reject unknown fields (`extra=forbid`); a test tries to attach a canary string via every event type and fails. | M2 |
| OBS-AC4 | Every `llm_call` has provider, model, input/output tokens, cost, duration; run totals equal the sum of events. | M4/M5 |
| OBS-AC5 | Every retry has `attempt ≥ 2`, `retry_of_seq` → an earlier failed event, and a `retry_reason`. | M5 |
| OBS-AC6 | Every `tool_call` has tool name, permission, outcome, duration; rejected calls name the rail. | M5 |
| OBS-AC7 | Every non-`ok` event has `error.code` + `category`; a failed run's final event carries the run's `error_code`. | M2–M5 |
| OBS-AC8 | Canary scan: no planted identifier in `agent_events` or in log output (with `TRACE_CONTENT=false`). | each |
| OBS-AC9 | `guardrail` events carry `engine` (`harness`/`nemo`) and `action`. | M5/M5b |
| OBS-AC10 | Dashboard timeline renders a happy run, a retry run, a budget-exceeded run and a blocked run from fixtures. | M5 |
| OBS-AC11 | **Worker boundary (v0.4):** stage events for text_extraction/header_dates/redaction/gate are written by the supervisor from the worker's result (the worker never writes to the DB); a `verification` stage event exists for every run that reached it, with pass/fail and the failed check number only; every fail-closed outcome (ADR-19/25) shows its error code and **no `llm_call` event** in that run. | M3 |

### ADR-18 Typed, allowlisted, flat-with-parents trace
*What:* a closed set of Pydantic event models stored as flat rows with `parent_seq`. *Why:* the allowlist makes PHI
leakage structurally hard (§9); flat rows are simple to query and index in Postgres; parent links give the tree.
*Alternatives:* free-form JSON logs (easy, but PHI can slip in and nothing is queryable); OpenTelemetry now (right
long-term, heavy for a learning MVP — shape kept compatible); nested JSON document per run (one blob, no filtering).
*Trade-off:* adding a new kind of information means changing the model and migrating — intentional friction.

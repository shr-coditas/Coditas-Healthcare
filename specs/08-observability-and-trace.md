# 08 — Observability: Execution Trace Structure

Status: Draft · Spec version: v0.5 · trace schema version: 2 (file introduced in v0.2). Implements CLAUDE.md §9. Table mapping lives in 03 (`agent_events`); the loop that
emits events is in 04.

**v0.5 (trace schema 2, D10 in 09):** one `stage` event per stage instead of `stage_started`/`stage_finished`; 14
columns instead of 28; type-specific data only in a typed `detail`; provider, model and prices come from the run's
`config_snapshot`; run totals are computed from events, not stored; `warned` outcome added.

## 1. Goals and non-goals

**Goals:** make one run fully explainable after the fact — which stages ran, which tools the agent called, how long each
step took and how many tokens it used, what failed, what was retried, and which model did the work — **without ever
storing PHI**.

**Non-goals (MVP):** distributed tracing across services (there is one process), OpenTelemetry/Jaeger/Grafana
(the shape below deliberately maps to OTel spans — trace → span → parent — so we can export later, but we add no
dependency now), metrics dashboards beyond per-run and per-eval views, per-call provider metadata (request ids, pacer
waits, stop reasons — see §3 for what replaces them).

## 2. Model: one trace per run, a tree of events

- **Trace** = one `processing_run`. `trace_id` = `run_id`. Reprocessing creates a new run, hence a new trace.
- **Event** = one step, one row, written when the step **ends**. Events form a tree through `parent_seq`; `seq` is a
  per-run counter (also the display order). Stored flat in `agent_events`; the API returns the flat list and the UI
  builds the tree.
- Hierarchy (two levels):

```
run (trace)
└─ stage            intake · text_extraction · header_dates · redaction · gate · verification · llm_extraction · validation · persist
                    (text_extraction … gate execute in the **worker** and are reported from its result; `verification` is the supervisor's ADR-25 check)
   ├─ guardrail      input / tool-policy / output rail decisions
   ├─ llm_call       one model request/response
   ├─ tool_call      one tool execution
   ├─ validation     harness or check_extraction findings
   ├─ budget_exceeded
   └─ error
```

**Stage events and `seq` reservation.** A stage is **one** row of type `stage`. When the stage starts, the harness
**reserves** the next `seq` for it (in memory) and gives it to every child as `parent_seq`; children are inserted as
they finish (with higher seqs); the stage row itself is inserted, with the reserved `seq`, its `outcome` and its
`duration_ms`, when the stage ends. Every row is therefore append-only and every `parent_seq < seq` holds.

*Consequence of a crash mid-stage:* the interrupted stage has no row, its children are present, and its reserved `seq`
is a gap. That is the visible signature of an interrupted stage; `processing_runs.current_stage` names it and the
startup sweep (M8) marks the run `failed(interrupted)`. Runs that finish normally have no gaps.

*Alternatives considered:* two rows per stage (`stage_started`/`stage_finished`, the v0.4 design — explicit
"unfinished" marker, twice the stage rows and a `ref_seq` link); updating the stage row at the end (breaks
append-only); no `parent_seq` (simpler, but the tree is implicit in ordering). *Trade-off accepted:* an interrupted
stage is detected from a gap + the run's `current_stage` instead of from an unmatched start row.

## 3. Event structure

Columns (every event; types and constraints in 03):

| Field | Meaning |
|-------|---------|
| `run_id`, `seq`, `parent_seq` | identity and tree position; `parent_seq` is the enclosing stage's reserved seq (null for stages) |
| `event_type` | `stage`, `llm_call`, `tool_call`, `validation`, `guardrail`, `budget_exceeded`, `error` |
| `name` | stable machine name: stage name, tool name, rail name, rule group (`check_extraction`, `harness_validation`) |
| `outcome` | `ok` · `error` · `rejected` (blocked by a guardrail/validator/policy) · `skipped` · `warned` (flagged, not blocked) |
| `error_code` | readable code, required when outcome is `error` or `rejected` — e.g. worker failures `extraction_timeout`, `worker_memory_exceeded`, `worker_crashed`, `worker_isolation_unavailable`, `ocr_unavailable` (ADR-19); redaction fail-closed `worker_protocol_error`, `redaction_failed`, `phi_gate_blocked`, and the ADR-25 check codes on the `verification` stage (01); provider `provider_timeout`, `provider_rate_limited`, `output_truncated`; output `invalid_output`, `ungrounded_rows`; tools `tool_not_allowed`, `tool_args_invalid`; budgets `budget_max_steps`, `budget_max_llm_calls`, `budget_max_tokens`, `budget_wall_clock`. **Codes only, never exception messages** (R-10). |
| `attempt` | starts at 1; a retry has `attempt ≥ 2`. The attempt it repeats is the latest earlier event in the same run with the same `event_type` and `name`; the reason for the retry is that event's `error_code` |
| `duration_ms` | wall-clock duration (monotonic clock); the start time is `created_at − duration_ms` |
| `input_tokens`, `output_tokens` | `llm_call` only (including LLM-backed rails, which are recorded as `llm_call` children of the stage) |
| `detail` | per-type object, every key required, `extra="forbid"` |

`detail` per event type (v0.5):

| Event type | `detail` | Example |
|------------|----------|---------|
| `tool_call` | `{tool_name}` | `{"tool_name": "get_page"}` |
| `validation` | `{failed_rules: [{rule, row, test, field}]}` — same finding shape as 05 §3 (no `severity`, no values); `[]` if all passed | `{"failed_rules": [{"rule": "value_not_in_snippet", "row": 4, "test": "Glucose", "field": "value"}]}` |
| `guardrail` | `{engine}` — `harness` or `nemo`; the decision is `outcome` (`ok` = pass, `rejected` = block, `warned` = warn); the rail is `name` | `{"engine": "nemo"}` |
| `stage`, `llm_call`, `budget_exceeded`, `error` | `{}` | `{}` |

What moved where, so nothing in CLAUDE.md §9 is lost:

| Information | v0.5 location |
|-------------|---------------|
| model and provider | run `config_snapshot` (one model per run, ADR-07) |
| cost | computed at report time: tokens × price from `config/model_prices.yaml` (version in `config_snapshot`); 0 on the Groq free tier |
| truncated output / stop reason | `error_code = output_truncated` on the `llm_call` |
| which budget was exceeded | `error_code` on the `budget_exceeded` event (`budget_max_llm_calls`, …) |
| retry linkage and reason | `attempt` + the previous same-name event's `error_code` |
| stage counts (pages, method per page, OCR quality, placeholders per category) | read from `redactions.pages` (03) — not duplicated into the trace |
| failed verification check | the check's readable code as the `verification` stage's `error_code` (01 ADR-25) |
| trace schema version | run `config_snapshot` |

Test names (`test`) are the only document-derived strings allowed in a trace. They come from the **redacted** text
and are already part of the result; values are never written. Prompt/response bodies are **not** recorded unless
`TRACE_CONTENT=true` (dev + synthetic only, R-15); reasoning text is never recorded.

Every event type is a Pydantic model with `extra="forbid"`. The only way to put data in a trace is to add a typed
field to the model — free-text/PHI cannot "leak in" through a stray dict (ADR-18).

## 4. Example (agent run with one repair retry; synthetic, abbreviated)

Rows in insertion order; the stage's seq 1 was reserved at stage start and its row is inserted last.

```jsonc
[
 {"seq":2, "parent_seq":1, "event_type":"guardrail",  "name":"injection_input_rail","outcome":"ok","duration_ms":3,
           "detail":{"engine":"nemo"}},
 {"seq":3, "parent_seq":1, "event_type":"llm_call",   "name":"extract","attempt":1,"outcome":"ok","duration_ms":2140,
           "input_tokens":1830,"output_tokens":120,"detail":{}},
 {"seq":4, "parent_seq":1, "event_type":"tool_call",  "name":"get_page","outcome":"ok","duration_ms":1,
           "detail":{"tool_name":"get_page"}},
 {"seq":5, "parent_seq":1, "event_type":"llm_call",   "name":"extract","attempt":1,"outcome":"ok","duration_ms":3050,
           "input_tokens":4100,"output_tokens":900,"detail":{}},
 {"seq":6, "parent_seq":1, "event_type":"validation", "name":"check_extraction","outcome":"rejected",
           "error_code":"ungrounded_rows","duration_ms":4,
           "detail":{"failed_rules":[{"rule":"value_not_in_snippet","row":4,"test":"Glucose","field":"value"}]}},
 {"seq":7, "parent_seq":1, "event_type":"llm_call",   "name":"extract","attempt":2,"outcome":"ok","duration_ms":2900,
           "input_tokens":4300,"output_tokens":880,"detail":{}},
 {"seq":8, "parent_seq":1, "event_type":"tool_call",  "name":"submit_extraction","outcome":"ok","duration_ms":2,
           "detail":{"tool_name":"submit_extraction"}},
 {"seq":1, "parent_seq":null,"event_type":"stage",    "name":"llm_extraction","outcome":"ok","duration_ms":8120,"detail":{}}
]
```

Seq 7 is attempt 2 of `extract`; it repeats seq 5, and the reason is the `ungrounded_rows` code of the validation that
rejected seq 5's draft.

## 5. Run-level totals (computed, not stored)

Tokens, LLM-call count, retry count (`attempt > 1`), guardrail blocks (`guardrail` with `outcome = rejected`) and
duration are **computed from `agent_events`** by one SQL query/view per run; `processing_runs` stores no counters (03,
v0.5). There is therefore no "rollup equals sum" invariant to maintain. Cost is tokens × the price version recorded in
`config_snapshot`.

"Extraction quality" at runtime (§9) = proxy signals computed from events/results: validation status, error/warning
counts by rule, grounding pass rate, retry count. True accuracy is offline only (07, T5). No model confidence is
involved (see 05).

## 6. Where trace data is visible

- API: `GET /runs/{id}/events` (flat list, ordered by `seq`; no PHI by construction) and the computed totals.
- Dashboard (M2 stage timeline → M5 full timeline): stage bars with durations; per-step rows with tool, tokens,
  outcome, error code, "attempt 2 of `extract`"; failed/rejected/warned steps highlighted; totals header (tokens,
  calls, retries, cost from the price config, model from `config_snapshot`).
- Eval (M6): reads events to produce token/latency/retry-rate and guardrail-engine comparisons
  (`detail->>'engine'`).
- Logs: the safe logger emits only `{run_id, seq, event_type, name, outcome, error_code, duration_ms}` — the trace is
  the system of record, logs are a pointer to it.

## 7. Acceptance criteria and where they are built

| ID | Criterion | Milestone |
|----|-----------|-----------|
| OBS-AC1 | One `stage` event for every stage that ended, with its duration; a run killed mid-stage leaves that stage's reserved `seq` as a gap, its children present, and `current_stage` naming it. | M2 |
| OBS-AC2 | `seq` is unique and gapless for every run that ended normally; every `parent_seq` is lower than the child's `seq` and is the seq of a `stage` event of the same run. | M2 |
| OBS-AC3 | Event models reject unknown fields (`extra=forbid`) and missing `detail` keys; a test tries to attach a canary string via every event type and fails. | M2 |
| OBS-AC4 | Every `llm_call` has input/output tokens and duration; run totals computed from events match a hand-counted fixture; model and provider are read from `config_snapshot`. | M4/M5 |
| OBS-AC5 | Every retry has `attempt ≥ 2`, and an earlier event in the same run with the same type and name has a non-null `error_code` (the retry reason). | M5 |
| OBS-AC6 | Every `tool_call` has `detail.tool_name`, outcome and duration; a call refused by policy has `outcome = rejected` and an `error_code` (`tool_not_allowed`, `tool_args_invalid`). | M5 |
| OBS-AC7 | Every `error`/`rejected` event has an `error_code`; a failed run's last event carries the run's `error_code`. | M2–M5 |
| OBS-AC8 | Canary scan: no planted identifier in `agent_events` or in log output (with `TRACE_CONTENT=false`). | each |
| OBS-AC9 | `guardrail` events carry `detail.engine` (`harness`/`nemo`) and an outcome of `ok`, `rejected` or `warned`. | M5/M5b |
| OBS-AC10 | Dashboard timeline renders a happy run, a retry run, a budget-exceeded run and a blocked run from fixtures. | M5 |
| OBS-AC11 | **Worker boundary (v0.4):** stage events for text_extraction/header_dates/redaction/gate are written by the supervisor from the worker's result (the worker never writes to the DB); a `verification` stage event exists for every run that reached it, with `outcome` and, on failure, the failed check's code only; every fail-closed outcome (ADR-19/25) shows its error code and **no `llm_call` event** in that run. | M3 |
| OBS-AC12 | **`validation` detail (v0.5):** `failed_rules` uses the 05 §3 finding shape; report-level findings have `row` and `test` null; no finding contains a value. | M4 |

### ADR-18 (revised v0.5) Typed, allowlisted, flat-with-parents trace
*What:* a closed set of Pydantic event models stored as flat rows with `parent_seq`; columns only for what is filtered,
ordered or summed; everything type-specific in a typed `detail`. *Why:* the allowlist makes PHI leakage structurally
hard (§9); flat rows are simple to query and index in Postgres; parent links give the tree; a small column set is easier
to learn and keep consistent. *Alternatives:* free-form JSON logs (easy, but PHI can slip in and nothing is queryable);
OpenTelemetry now (right long-term, heavy for a learning MVP — shape kept compatible); nested JSON document per run
(one blob, no filtering); the v0.4 28-column table (every attribute queryable, but most columns null on most rows).
*Trade-off:* adding a new kind of information means changing the model and migrating — intentional friction; filtering
on a `detail` key (e.g. guardrail engine) uses a jsonb expression, acceptable at MVP volume and indexable later.

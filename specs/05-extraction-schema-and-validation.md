# 05 — Extraction Schema and Deterministic Validation

Status: Draft · Spec version: v0.5 · `schema_version`: 1.1. Implemented as Pydantic models in M4; JSON Schema is generated from them.

## 1. Design rules

- **Unavailable or uncertain values are explicit**, never null-by-accident: every field has a `status`.
- Values are kept **as printed** (`value.raw`), plus a parsed numeric view only under a defined locale rule (§2.2). Never converted, never silently
  interpreted.
- The result contains **no patient identifiers** (Q7). The only person-linked data are dates (Q4).
- **Provenance is mandatory (ADR-17):** every extracted field is traceable to a **source page** and a **redacted-text
  snippet**. A field without provenance cannot be `present`.
- **No model confidence anywhere (v0.2).** The LLM is never asked how sure it is, and no self-reported score is stored,
  displayed, or used in any rule. Trust comes only from deterministic checks (grounding, numeric, range, completeness).
  Uncertainty is expressed only through the explicit `status` (`present|missing|uncertain`), which a *rule or a human*
  can set — see §4. (OCR word confidence is a measured engine output, not a model self-report; it is kept for V-O1 only.)
- Free-text/narrative fields are deliberately absent (no interpretation, no summary — scope §2).

## 2. Schema (`schema_version: "1.1"`)

```jsonc
{
  "schema_version": "1.1",
  "report": {
    "lab_name":        { "status": "present|missing|uncertain", "value": "string|null", "provenance": "<Provenance>|null" },
    "collection_date": { "status": "present|missing|uncertain", "value": "YYYY-MM-DD|null", "raw": "printed date text|null",
                         "format_basis": "iso|month_name|component_gt_12|symmetric|document_evidence|null",
                         "ambiguity_reason": "code|null  (see §2.3)", "provenance": "<Provenance, origin=deterministic_header>|null" },
    "report_date":     { "...same fields as collection_date..." },
    "specimen_type":   { "status": "...", "value": "string|null", "provenance": "<Provenance>|null" }
  },
  "results": [
    {
      "row_id": 1,
      "test_name":   "string (verbatim)",
      "value": {                                // see §2.2 for the exact behaviour per document value
        "status":     "present|missing|uncertain",
        "raw":        "string|null",            // verbatim incl. any comparator, excl. flag and unit; e.g. '<0.5', '13.2', 'Negative'
        "kind":       "numeric|qualitative|unparsed|null",
        "comparator": "<|<=|>|>=|null",
        "numeric":    13.2                      // null unless kind=numeric
      },
      "unit":        { "status": "...", "value": "string|null" },
      "reference_range": {
        "status": "present|missing|uncertain",
        "raw": "string|null",                  // e.g. '12.0 - 15.5'
        "low": 12.0, "high": 15.5               // null if not parseable
      },
      "flag":        "H|L|HH|LL|A|N|null",       // copied from document only; null = none printed
      "provenance":  "<Provenance>"             // required for every row; covers all fields of the row
    }
  ],
  "extraction_notes": ["code strings only, e.g. 'no_reference_ranges_found'"]   // no free text
}
```

There is **no** `confidence`/`confidence_hint` field (removed in v1.1). `report.collection_date/report_date` are filled
by the **deterministic header extractor**, not the LLM. The LLM schema omits them; the harness merges them before
validation.

### 2.1 The `Provenance` object (ADR-17)

```jsonc
{
  "page": 1,                                   // 1-based page_no in redactions.pages (03)
  "snippet": "Hemoglobin   13.2   g/dL   12.0 - 15.5",   // verbatim REDACTED text, ≤ 2 lines
  "snippet_span": { "start": 412, "end": 456 },          // offsets into redactions.pages[page].text for that page
  "field_spans": {                                        // offsets inside `snippet`, per extracted field
    "test_name": [0, 10], "value": [13, 17], "unit": [20, 24],
    "reference_range": [27, 38], "flag": null
  },
  "origin": "llm_quoted | deterministic_header",
  "ocr": { "min_line_quality": 71.0, "mean_line_quality": 88.4 }   // OCR engine measurement (ADR-23); null for pdf_text pages and for missing fields
}
```

`ocr` is computed from `line_ocr[].mean_conf` (03) of the lines the snippet covers: `min_line_quality` = the **lowest
line mean** among those lines (not the worst single word); `mean_line_quality` = the average of those line means.

Who produces what (this split is the point — the model cannot invent locations):

| Part | Produced by |
|------|-------------|
| `page`, `snippet` | the LLM (it quotes; it is told to copy verbatim) |
| `snippet_span`, `field_spans` | **the harness**, by searching the redacted page text — never the LLM |
| `ocr` quality object | **the harness**, from the worker's per-line OCR measurements of the snippet's lines (ADR-23) — never the LLM |
| `origin = deterministic_header` provenance | the header extractor (see below) |

- The snippet is **redacted text only**. It is always checked against the stored `redactions.pages[].text`, which is
  immutable per run, so spans stay valid for the life of the run and the reviewer UI can highlight them at any time.
- A field with `status: missing` has `provenance: null` and an empty span; that *is* its traceability ("looked, not
  printed"). The UI shows it as "not found on any page".
- **Header dates** (`collection_date`, `report_date`) — locally extracted, never by the LLM (ADR-09, v0.2 rules):
  1. Extraction runs locally, **inside the processing worker** (ADR-19), on the *unredacted* text **before** redaction (Q4).
  2. The extraction function returns the date **and its source metadata together** —
     `HeaderDate{field, value, raw, status, format_basis, ambiguity_reason, source{page, label, original_span}}`.
     `source.original_span` and the original line exist **in the worker's memory only and never cross the pipe**; `raw` is the printed date text (same
     sensitivity class as `value`, already stored locally under Q4 — it is not the surrounding source line).
     Ambiguous dates are never silently interpreted (§2.3).
  3. The worker's redactor then maps that span through its redaction offset map and produces the persisted provenance:
     `page` + the **redacted** evidence line (e.g. `Collected: [DATE]`) + span in the redacted page, `origin =
     deterministic_header`. **Only redacted evidence is stored; the original unredacted source line is never stored**
     (ADR-05) and is discarded when the worker exits; the supervisor additionally checks the evidence line appears verbatim in the redacted page and does not contain the date value (ADR-25 check 8).
  4. **The LLM is never asked to generate, confirm or see provenance (or values) for these fields.** The LLM schema and
     prompt omit them; a model reply that contains them is rejected (`extra=forbid`); a test asserts the LLM
     request contains no date-field instructions and no header-date value.
  V-G2 does not apply (value deliberately absent from the redacted snippet); the UI labels them "value from header
  (redacted in text)".
- Human corrections (M7) never overwrite provenance: a corrected field keeps the machine provenance and gains
  `corrected: true`. A correction (03 `reviews.corrections`) carries a replacement value, not new provenance; the
  reviewer cannot cite a different location in the MVP (v0.5).

### 2.2 How each kind of document value is represented

Principle: **preserve what is printed, interpret only under a defined rule, otherwise say so explicitly.** `value.raw`
is always the verbatim printed value (never reformatted); interpretation lives in separate fields. The unit, the flag
and the value are separate fields even when printed together, and each has its own span in the shared snippet.

Defined locale rule (the only one in v1): **en-US** (Q8). `.` is the decimal separator; `,` is accepted *only* as a
thousands separator in correctly grouped numbers (`1,200`, `12,345.6`). Anything else with a comma is **not
interpreted** (no guessing between `13,5` = 13.5 and 135).

| Document shows | `value` | Other fields | Behaviour |
|----------------|---------|--------------|-----------|
| `13.5` | `raw:"13.5"`, `kind:numeric`, `numeric:13.5`, `comparator:null` | — | Preserve numeric value |
| `< 0.5` | `raw:"< 0.5"`, `kind:numeric`, `comparator:"<"`, `numeric:0.5` | — | Preserve the operator (`≤`/`≥` map to `<=`/`>=` in `comparator`; `raw` keeps the printed glyph) |
| `> 100` | `raw:"> 100"`, `kind:numeric`, `comparator:">"`, `numeric:100` | — | Preserve the operator |
| `Negative` | `raw:"Negative"`, `kind:qualitative`, `numeric:null`, `comparator:null` | — | Preserve qualitative value; no normalisation (`NEG` stays `NEG`) |
| `Not detected` | `raw:"Not detected"`, `kind:qualitative`, `numeric:null` | — | Preserve qualitative value |
| *(empty cell)* | `status:missing`, `raw:null`, `kind:null`, `numeric:null` | row kept if test name is present | Represent as **missing**; never guessed, never filled from a reference range. Only a truly empty cell is `missing`: printed placeholders like `N/A`, `--`, `*` are preserved verbatim as `qualitative`. |
| `13,5` | `status:uncertain`, `raw:"13,5"`, `kind:unparsed`, `numeric:null` | warning V-N3 | **Not silently interpreted** — no locale rule covers it; reviewer decides |
| `13.5 H` | `raw:"13.5"`, `kind:numeric`, `numeric:13.5` | `flag:"H"` | Flag copied as printed by the document, separate span; never recomputed |
| `13.5 mg/dL` | `raw:"13.5"`, `kind:numeric`, `numeric:13.5` | `unit.value:"mg/dL"` | Original unit preserved verbatim; never converted |

**Two additional guarantees (v0.3):**

1. **A missing numeric value is never zero.** `numeric` is non-null **only** when `kind = numeric` *and* it was parsed
   from `raw`. Empty, `missing`, qualitative, `unparsed` and failed-parse values all give `numeric = null` — never `0`,
   `0.0`, `NaN` or an empty string. A genuine printed zero (`0`, `0.0`) is `numeric = 0` with `raw` showing it, so
   "zero" and "absent" are always distinguishable. The same holds for `reference_range.low/high` and for dates (no
   epoch/default date). Implementation rule: the parser returns `None` on any failure; no `or 0`, no `float("")` coercion,
   no schema default of `0`; aggregates (V-C2) skip nulls. Enforced by validator **V-N4** and a fuzz-style unit test
   feeding empty, whitespace-only, `--`, `N/A`, `ND`, `-`, `.`, `,` and asserting `numeric is None`.
2. **The original printed representation is always preserved.** `value.raw` (and `reference_range.raw`, `unit.value`,
   date `raw`) keep exactly what is printed: trailing zeros (`13.50`), leading zeros, `+`/Unicode minus, `≤`/`≥` glyphs,
   inner spacing (`< 0.5`). `numeric` is only a parsed *view* of it and may lose formatting (`13.50` → `13.5`). V-G2 requires
   `value.raw` to appear in the snippet **character for character** (no case-folding or reformatting).

Extra rows for the table-driven test: `0` → `raw:"0"`, `numeric:0`; `0.0` → `raw:"0.0"`, `numeric:0`; `13.50` →
`raw:"13.50"`, `numeric:13.5`; empty → `numeric:null` (**not** 0); `-` / `N/A` → `qualitative`, `numeric:null`.

These cases are a **table-driven test** (M4-AC13), implemented first as parser/validator unit tests and then
included, with their variants (`≥`, `<=0.5`, `1,200`, `13.5H`, lone `H`), in the synthetic dataset (07).

### 2.3 Header-date handling and ambiguous dates

Principle (same as for values): **determine the format from evidence; if it cannot be determined, do not guess.**
Applies to `collection_date` and `report_date` (extracted locally, never by the LLM).

| Printed date | Result | `format_basis` / `ambiguity_reason` |
|--------------|--------|-------------------------------------|
| `2025-04-03`, `2025/04/03` | present, `2025-04-03` | `iso` |
| `03 Apr 2025`, `April 3, 2025` | present, `2025-04-03` | `month_name` |
| `13/04/2025` | present, `2025-04-13` (13 cannot be a month ⇒ day-first) | `component_gt_12` |
| `04/13/2025` | present, `2025-04-13` month-first | `component_gt_12` |
| `05/05/2025` | present (same either way) | `symmetric` |
| `03/04/2025`, no other evidence | **uncertain**, `value:null`, `raw:"03/04/2025"` | `ambiguous_day_month` |
| `03/04/2025`, and the same document has an unambiguous numeric date implying an order, or a printed format hint (`MM/DD/YYYY`) next to the label | present, order taken from that evidence, **recorded** | `document_evidence` |
| the document's own evidence conflicts | **uncertain** | `conflicting_format_evidence` |
| `03/04/25`, `3-4-25` (two-digit year) | **uncertain** (century and order not guessed) | `two_digit_year` |
| `31/02/2025`, `13/13/2025` | **uncertain** | `invalid_date` |
| `April 2025`, `04/2025` | **uncertain** (not a full date; no day invented) | `partial_date` |
| two different dates under the same label | **uncertain** | `conflicting_candidates` |
| text that is not a recognisable date | **uncertain** | `unrecognized_format` |
| label with no date / no label found | `missing` | — |

No default locale for numeric dates (not even US order), no inferred year, no date taken from anywhere but a
labelled header field. The reviewer resolves `uncertain` dates in M7 (the choice is recorded as a correction). **Decision (Q22, kept in v0.4):
no en-US default, even for US-style documents.**

### 2.4 The LLM-facing schema (v0.4, ADR-07)

Groq strict structured output (M4) requires every field to be required, `additionalProperties:false`, nullability via unions, and no
constructs strict mode rejects. The harness schema (§2) uses optional fields and richer types, so the model is shown a **separate
LLM-facing Pydantic model** whose JSON Schema is generated from it:
- every property required; missing values are expressed as `status:"missing"` with nulls, never by omitting a key;
- **omits** everything the model must not produce: header dates, `provenance.snippet_span`/`field_spans`/`ocr`, `origin`, `corrected`,
  row ids, validation results;
- carries only `page` and `snippet` per row/field as provenance, plus `value.raw` (and the parsed view `kind/comparator/numeric`
  that the harness will re-derive and compare, V-N1/V-N2);
- a **mapper** converts a validated LLM draft into the harness model; extra or unknown keys in the reply are rejected (`extra=forbid`);
- in the M5 tools-only loop the same LLM-facing schema is the parameter schema of `submit_extraction`, and its arguments are
  validated by the harness (tool arguments are not strict-schema enforced by the provider).

## 3. Deterministic validation rules

Severity (ADR-24): **C** = critical, **W** = warning. A critical rule has one of two effects, shown in the *Effect* column of §3.1: **stop** (processing ends; no approvable result is produced — V-S1 keeps its last draft as `invalid_output` for inspection) or **reject** (a result is stored with `validation_status=failed`; it cannot be approved until the criticals are cleared). A **W** rule only flags the result for review. **Only the rules listed in §3.1 as "marks uncertain" ever change a field's `status` to `uncertain`** — no other rule does, and the model never does.
Each rule is a pure function `(result, redacted_doc, extracted_meta) -> list[Finding]`, unit-tested with positive and
negative cases, and exposed to the agent through `check_extraction` (04).

**Rule ids vs codes (v0.5):** `V-*` ids are the stable references used in specs, ADRs and test names. Each rule also
has a **readable code** (column *Code*), and that code is what the system writes — in `validation_report`, in
`validation` trace events and in the dashboard. The mapping is data in `config/` next to the severity table.

| Rule | Code | Sev | Check |
|------|------|-----|-------|
| V-S1 | `schema_invalid` | C | Valid against schema; enums respected; no extra fields; no free-text beyond allowed fields. |
| V-G1 | `snippet_not_on_page` | C | `provenance.snippet` appears in the redacted text of `provenance.page` (whitespace/case-normalised); harness resolves `snippet_span`. |
| V-G2 | `value_not_in_snippet` | C | `value.raw` (when `value.status` ≠ missing) appears inside the snippet **character for character** (not applied to `origin=deterministic_header`). |
| V-G3 | `test_not_in_snippet` | C | `test_name` appears inside the snippet (same logical line). |
| V-G4 | `unit_not_in_snippet` | W | `unit` (if present) appears inside the snippet. |
| V-G5 | `missing_provenance` | C | Every field with `status: present` (and every row) has provenance with a resolved span; `field_spans` exist for each present sub-field. Missing provenance ⇒ error, never silently allowed. |
| V-G6 | `snippet_ambiguous` | W | Snippet occurs more than once on the page (span is ambiguous; first occurrence used, reviewer is told). |
| V-G7 | `placeholder_in_field` | W | A redaction placeholder (`[NAME]`, `[DATE]` …) falls inside a field span — over-redaction may have altered the value (R-09). |
| V-N1 | `numeric_mismatch` | C | `value.numeric` equals the number parsed from `value.raw` under the en-US rule (§2.2). `kind=numeric` ⇒ numeric non-null; `qualitative`/`unparsed`/missing ⇒ numeric and comparator null. |
| V-N2 | `comparator_mismatch` | C | `value.comparator` matches the operator printed in `value.raw` (and is null when none is printed). |
| V-N3 | `unparsed_comma_value` | W | `value.raw` contains a comma not valid as an en-US thousands separator (e.g. `13,5`): must be `kind=unparsed`, `status=uncertain`; flagged for the reviewer. |
| V-N4 | `numeric_must_be_null` | C | `numeric` is null whenever `value.status` is missing/uncertain or `kind` ≠ numeric (a missing value is never `0`); `numeric = 0` only if `raw` parses to zero. Same for `reference_range.low/high`. |
| V-M1 | `value_missing` | W | Row with `value.status = missing` (test listed, value empty). |
| V-S2 | `flag_or_unit_in_value` | C | `flag`, `unit` and `value.raw` are separate: `value.raw` must not contain the printed flag token or unit text (e.g. `13.5 H`, `13.5 mg/dL` ⇒ raw `13.5`). |
| V-R1 | `invalid_reference_range` | C | If `reference_range.low/high` set: `low ≤ high` and both appear in `reference_range.raw` and in the quote. |
| V-F1 | `flag_range_mismatch` | W | (only when `value.kind=numeric`) Flag consistent with range: numeric < low ⇒ `L`/`LL`; > high ⇒ `H`/`HH`; inside ⇒ `N`/null. (Mismatch is a **signal** of an OCR/extraction error; we never auto-correct.) |
| V-U1 | `unknown_unit` | W | Unit not in the known-units list (list is data in `config/`, extendable; no conversion). |
| V-D1 | `duplicate_row` | W | Duplicate (`test_name`, `value.raw`, `page`) rows. |
| V-D2 | `implausible_date` | W | (present dates only) `collection_date` after `report_date`, in the future, or before 1900. |
| V-D3 | `ambiguous_date` | W | A header date is `uncertain` (ambiguous order, two-digit year, partial/invalid/conflicting/unrecognised); the finding names the date field, the specific `ambiguity_reason` code is on that field in `result_json`; never a guessed date. |
| V-C1 | `no_result_rows` | C | Zero result rows. |
| V-C2 | `possible_missed_rows` | W | Deterministic count of "result-looking" lines (name + number + unit pattern) exceeds extracted rows by more than 10 % ⇒ possible missed rows. |
| V-O1 | `low_ocr_quality` | W | The snippet's `ocr.min_line_quality` / `mean_line_quality` (Tesseract word-confidence aggregate for the snippet's lines, ADR-23) is below the configured threshold. Warn only — it never changes the value or marks the field uncertain. This is an OCR engine measurement, not an LLM confidence. |
| V-P1 | `phi_in_output` | C | Residual-PHI scan over all string fields finds a hit ⇒ quarantine (`blocked`). |
| V-I1 | `possible_injection` | W | An input-rail (NeMo Guardrails, ADR-16) flagged the source text as a possible injection attempt (carried from the `guardrail` trace event; no separate regex detector is built). |

`validation_status`: any C-reject finding ⇒ `failed`; else any W ⇒ `passed_with_warnings`; else `passed`. A C-stop
finding ends the run (`failed`/`blocked` with its code); the only C-stop that stores a result row is V-S1, whose last
JSON-parseable draft is stored with `validation_status = invalid_output` (never approvable, 03).

**Finding format (v0.5).** Every finding — in `extraction_results.validation_report`, in the `failed_rules` of a
`validation` trace event (08), and from `check_extraction` (04) — has the same shape:
`{rule, severity, row, test, field}` (the trace event omits `severity`). `rule` is the readable code; `severity` is
`critical` or `warning`; `row` is the result's `row_id` and `test` its `test_name`, both **null for report-level
findings**; `field` names what failed (`value`, `unit`, `reference_range`, `flag`, `provenance`, or a report-level
field such as `collection_date`, `report_date`, `results`). No values are written into a finding.

```jsonc
{"rule": "value_not_in_snippet", "severity": "critical", "row": 4,    "test": "Glucose", "field": "value"}
{"rule": "ambiguous_date",       "severity": "warning",  "row": null, "test": null,      "field": "collection_date"}
{"rule": "no_result_rows",       "severity": "critical", "row": null, "test": null,      "field": "results"}
```

After human corrections (M7) the same validators re-run on `result_json` with the review's corrections applied
(`apply_corrections`, computed, not stored — 03). Approval is blocked while any C
remains, unless the reviewer marks the field `missing`/`uncertain` explicitly (an honest "can't read this" is valid).

### 3.1 Severity model and effects (ADR-24, v0.4)

| Rule | Sev | Effect | Marks field uncertain? |
|------|-----|--------|------------------------|
| V-S1 schema | C | **stop** after the bounded repair retries (`failed(invalid_output)`; the last JSON-parseable draft is stored with `validation_status = invalid_output` for inspection and can never be approved; no row if nothing parsed) | no |
| V-P1 residual PHI in output | C | **stop** (`blocked`, output quarantined) | no |
| budget / limit breach (04) | C | **stop** (`failed(budget_exceeded)`) | no |
| V-G1, V-G2, V-G3, V-G5 grounding | C | **reject** | no — the reviewer corrects the row or marks it `missing`/`uncertain` |
| V-N1, V-N2, V-N4 value parsing | C | **reject** | no |
| V-S2 value/flag/unit separation | C | **reject** | no |
| V-R1 reference range | C | **reject** | no |
| V-C1 zero rows | C | **reject** | no |
| **V-N3** unparsed comma value (`13,5`) | W | flag for review | **yes → the `value` sub-field** (`kind=unparsed`, `status=uncertain`) — explicitly defined in §2.2 |
| **Date ambiguity** (§2.3 reasons; reported as V-D3) | W | flag for review | **yes → the date field** (value null, `raw` kept) — explicitly defined in §2.3 |
| V-G4, V-G6, V-G7, V-M1, V-U1, V-D1, V-D2, V-C2, V-F1, V-O1, V-I1 | W | flag for review (acknowledgement required to approve) | **no** |

Rules:
- **No other rule marks a field uncertain** without a spec change (an earlier open point proposed auto-downgrade from V-F1/V-O1; the decision is: **warn only**).
- Warnings never change values and are never silently dropped; each is shown with its field and rule id.
- Critical failures are never auto-"fixed" by the harness; the reviewer's correction is recorded in `reviews.corrections` (03).
- A reviewer marking a field `missing`/`uncertain` clears reject-type criticals on that field (an honest "can't read this" is valid) and is recorded in the audit trail.
- **Confirmed by you (round-4 follow-up):** this stop/reject split and the rule that only V-N3 and date ambiguity mark fields uncertain.
- The classification above is data in `config/` (rule id → severity/effect); changing it is a spec change.

## 4. Open design points for review

- Should `uncertain` rows be allowed to be approved as-is? (Proposal: yes, but they display prominently and are counted
  in the approval record.)
- Multiple specimen/panel sections with the same test name — `row_id` + `page` + snippet span disambiguate; no panel
  hierarchy in v1.
- Wrapped rows (test name on one line, value on the next): snippet may span ≤ 2 lines; V-G* normalise whitespace.
- **Decided (v0.4, ADR-24):** `uncertain` is set only by the rules marked in §3.1 (V-N3 and date ambiguity) or by the reviewer — never by the model, and not by every failing rule. V-O1 stays **warn-only** (approved in the round-4 review); its threshold is set from M6 data (M6-AC7).

## 5. Decision

### ADR-20 Lab values: preserve the printed form, interpret only under a defined rule (v0.3)
*What:* `value.raw` is verbatim; `kind`/`comparator`/`numeric` are a parsed view derived under one stated locale rule (en-US);
anything the rule cannot cover is `unparsed`/`uncertain`, never guessed; a missing value is `numeric = null`, never `0`.
*Why:* a silently reinterpreted or zero-filled lab value is the worst failure (R-34, R-01). *Alternatives:* normalise
everything to numbers (loses `<0.5`, qualitative results, and hides OCR doubt); accept European/US locale heuristics
(`13,5` guessed — rejected); store only parsed values (loses what was printed). *Trade-offs:* more rows reach the
reviewer as `uncertain`; accepted. Tests: M4-AC13, M4-AC15. Rules: V-N1–V-N4, V-M1, V-S2, V-G2.

### ADR-21 Header dates: determine the format from evidence, never guess (v0.3)
*What:* numeric dates whose day/month order cannot be determined from the date itself or from recorded document-level
evidence are `uncertain` with `raw` preserved and no value; no US/non-US default; two-digit years, partial, invalid and
conflicting dates likewise (§2.3). *Why:* `03/04/2025` read the wrong way changes a clinical date without any visible
sign. *Alternatives:* default to US order for a US-only product (simpler, silently wrong for some documents — open
question Q22, not adopted); ask the LLM (forbidden: dates never go to the LLM). *Trade-offs:* some ordinary US dates
need reviewer confirmation. Tests: M3-AC15. Rule: V-D3.

### ADR-17 Provenance = page + redacted snippet, with harness-computed spans
*What:* the model supplies only `page` and a verbatim `snippet`; the harness computes where it is. *Why:* "traceable"
must be verifiable by code, not by trusting the model; spans let the reviewer see the exact evidence and let eval
measure hallucination mechanically. *Alternatives:* row-level quote only (v1.0 — cannot show which part of the line
supports which field); model-supplied offsets (models are bad at counting characters, and it invites fabrication);
bounding boxes (needs OCR/PDF coordinates that redaction text doesn't preserve; deferred to M8 with the visual
derivative). *Trade-off:* snippets are redacted, so a redacted placeholder inside a value region can hide evidence —
caught by V-G7; header dates show a placeholder rather than the date.

### ADR-23 (new v0.4) OCR word confidence is retained as an OCR measurement — not LLM confidence
*What:* the worker keeps Tesseract's per-word confidences only as a per-line mean (`mean_conf`) for OCR pages, stored in
`redactions.pages[].line_ocr` (03, v0.5) and reduced by the harness into the provenance `ocr` object (§2.1: lowest line mean and
average of line means over the snippet's lines); PDF text-layer pages have none. (v0.5: the per-line `min_conf` — worst word —
was dropped; nothing used it.)
The UI labels it **"OCR quality (engine measurement)"**; evaluation (07) measures how it correlates with extraction errors; V-O1 may
warn. *Why:* it is real, deterministic evidence of how legible the page was, useful to reviewers and for evaluation, and it is
unrelated to model confidence, which stays removed. *Rules to keep it honest:* it is never produced or supplied by the LLM, never
asked of it, never used to decide a value or mark a field uncertain, and never named `confidence` outside the `ocr_`-prefixed names
(M4-AC11 grep allows only those). *Alternatives:* drop it (loses a useful legibility signal); keep per-word values (more stored data,
no review benefit); keep per-line worst-word `min_conf` too (v0.4; no rule or metric read it). *Trade-offs:* OCR confidence is Tesseract-specific and poorly calibrated; the UI shows it as a hint, not a verdict.

### ADR-24 (new v0.4) Validation severity: critical (stop/reject) vs warning; only defined rules mark fields uncertain
*What:* §3.1. *Why:* marking every field uncertain on any failure would destroy the signal (everything looks doubtful) and hide which
failures actually matter; instead failures are classified once, in data, and each effect is predictable. *Alternatives:* a single
error/warning split with auto-downgrade to uncertain (v0.3 open point — rejected by you); numeric scores (no confidence anywhere).
*Trade-offs:* a classification table to maintain and test (each rule has a positive and negative test plus an effect test, M4-AC17); a
real problem on a non-listed rule needs a spec change to become critical. Tests: M4-AC16/M4-AC17, M7 approval ACs.

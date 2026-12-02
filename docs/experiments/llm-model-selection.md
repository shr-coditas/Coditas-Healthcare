# LLM provider and model selection (single provider, MVP) — v0.4

Spec: `specs/00-requirements-analysis.md` Q1 · `specs/01-scope-and-architecture.md` ADR-07 · `specs/04-harness-concepts.md` §3.
Evidence dates: 2026-12-02 (round 3) and 2026-12-03 (round 4). **Synthetic healthcare documents only**, redacted text only.

## Decision history
- Round 3: OpenRouter · `deepseek/deepseek-v3.2` · DeepInfra selected (paid, ≈ $0.002/document).
- **Round 4 (current): you prefer a free provider** (the goal is learning the harness, not spending on model calls) and asked
  to evaluate **Groq `openai/gpt-oss-20b`** first, with **no provider abstraction**. Result: **Groq · `openai/gpt-oss-20b`
  selected, conditional on the live spike below.** The OpenRouter/DeepSeek record is kept only as a documented alternative
  (not implemented, not a config switch).

## Evaluation of Groq `openai/gpt-oss-20b` against the required capabilities
Source: Groq docs read 2026-12-03 (model page, structured-outputs, tool-use, rate-limits, your-data, reasoning, billing FAQ,
privacy policy, Services Agreement §4.2). "Summary-only" = the fetched page was truncated and the point came from a
model-made summary of the tail, so it must be re-verified in the spike.

| Requirement | What the docs say | Verdict |
|-------------|-------------------|---------|
| Context / output size | 131,072 context; 65,536 max output | **Pass** — a 15-page text report fits many times over |
| Extraction quality of a 20B model | Not documented; unknowable from docs | **Unknown → measured** (M4 spike on 10 synthetic docs, M6 on the full set). Risk R-33 |
| Structured output | JSON Schema Mode listed; model is in the **strict** (`strict:true`) table. Strict mode: "All fields must be `required` and objects must set `additionalProperties: false`"; optional fields not supported (summary-only); nullable via a union such as `["string","null"]` still listed in `required` (summary-only); enums, nested objects, arrays supported; `$defs`/`$ref` and `anyOf` supported (summary-only). Max nesting/size limits not stated. | **Pass with a design consequence** — the LLM-facing schema must be a *separate, flat-ish model* with every field required and nullable unions (05 §2.4). It cannot be the stored result schema |
| Tool calling | Local tool use: yes. **Parallel tool calls: no.** Arguments arrive as a JSON string to parse. `tool_choice`: not mentioned. A `strict` flag appears in a reasoning-page tool example but not in the tool-use page. | **Pass** — the M5 loop issues one tool call at a time; tool arguments are validated by the harness (not trusted as strict) |
| Structured output **and** tools together | "Streaming and tool use are not currently supported with Structured Outputs." | **Cannot combine.** Design: **M4 single-shot uses strict structured output with no tools; M5 loop uses tools and the final draft arrives as `submit_extraction` arguments, validated by the harness.** Never both in one request |
| Reasoning text | `reasoning_effort`: low/medium/high; reasoning returned in `message.reasoning` by default; `include_reasoning:false` excludes it; `reasoning_format` not supported for GPT-OSS (the page also says it must be set when using tools/JSON mode — an unreconciled contradiction). Default `max_completion_tokens` 1024 "may be too low". Whether reasoning tokens count toward the output limit is not stated. | **Pass with spike checks:** set `include_reasoning:false` (or strip `message.reasoning`), `reasoning_effort:low`, an explicit `max_completion_tokens`; never store/trace reasoning |
| Free-tier throughput | Row `openai/gpt-oss-20b`: **30 RPM, 1K RPD, 8K TPM, 200K TPD** — plan attribution unresolved (page says "base limits for the Developer plan"; the models page elsewhere shows 250K TPM). 429 on excess; cached tokens don't count. | **Binding constraint if 8K TPM is the free limit:** one ~5K-token request nearly fills a minute; 200K TPD ≈ 40 documents/day. Requires a **client-side token pacer** (inside `llm_client.py`), small prompts, and throttled/resumable evals (M6). Confirm real numbers at console.groq.com/settings/limits |
| Data terms | "By default, Groq does not retain customer data for inference requests"; inputs/outputs may be logged only for reliability troubleshooting or abuse investigation, retained up to 30 days; ZDR available to all customers in Data Controls; data held in US GCP buckets. Services Agreement §4.2: Groq is "not permitted to use Inputs or Outputs for training or fine-tuning" without permission; does not retain except as necessary. | **Acceptable for synthetic redacted text.** Gaps: no free-tier-specific statement found; the Data Processing Addendum was not read; no BAA (R-16) |
| Cost / access | Free tier exists; a payment method is needed only to upgrade to the Developer tier (whether the free tier itself needs a card: not stated) | **Pass** — free |

**Overall: suitable on paper; adopt, then verify with a live spike before M4 builds on it.** Not DeepSeek — a departure from your
earlier preference, made because you asked for a free provider and Groq lists no DeepSeek model.

## Live spike (M4, first task) — needs a Groq API key; synthetic redacted text only
Pass/fail each, record results in `docs/experiments/groq-gpt-oss-20b-spike.md`:
1. Confirm `openai/gpt-oss-20b` is still listed and not deprecated; read the account's **actual** free limits.
2. Strict structured output with the real LLM-facing schema (all required, nullable unions, nested arrays, enums): valid on 10 synthetic docs; note any schema construct Groq rejects.
3. Tool calling: one `submit_extraction` call with argument JSON that parses; behaviour with `tool_choice` set/unset.
4. Reasoning: `include_reasoning:false` works; `max_completion_tokens` large enough that reasoning does not truncate the answer; observed tokens per document.
5. Pacing: a request near the TPM limit gets 429 with `Retry-After`; the client pacer avoids it.
6. Quality smoke: extraction accuracy on the 10 docs (value, unit, range, flag, provenance snippet) — not a gate yet, a baseline.
7. Check whether the SDK accepts an injected HTTP transport (needed for scripted tests); otherwise use `httpx` directly.
8. *(Optional, not part of the spike — decided in review)* Data terms/DPA review is **deferred until real (non-synthetic) data is ever considered**; the synthetic-only rule (R-16) is the control for now.
If 2, 3 or 5 fail in a way the design cannot absorb, **stop and report** — no silent switch of provider.

## Alternative on record (not implemented)
OpenRouter · `deepseek/deepseek-v3.2` · pinned to DeepInfra: tools + structured outputs advertised together, ≈ $0.26 / $0.38 per
million tokens, request-level routing controls (`provider.only`, `allow_fallbacks:false`, `data_collection:"deny"`, `zdr`);
paid; DeepInfra's zero-retention wording unconfirmed. Switching would be a deliberate refactor of `agent/llm_client.py`.

Sources: Groq docs (models, model/openai/gpt-oss-20b, structured-outputs, tool-use, reasoning, rate-limits, your-data, billing-faqs,
legal/services-agreement); OpenRouter catalogue and endpoints API (queried 2026-12-02); DeepInfra data-privacy docs.

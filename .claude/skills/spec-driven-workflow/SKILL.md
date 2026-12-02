---
name: spec-driven-workflow
description: Use before implementing, changing or extending any feature, schema, API, tool or architectural decision in this project. Enforces the spec-first process from CLAUDE.md §10/§13 - read specs, update them first, acceptance criteria, edge cases, test plan, one milestone at a time, and a Definition of Done check.
---

# Spec-driven workflow

Specs in `specs/` are the source of truth (CLAUDE.md §10). Code follows specs. If code and spec disagree, fix the
spec first (with the user's approval), then the code.

## 1. Before writing any code

1. **Restate** the requirement in one or two sentences. If it is ambiguous, or implies a significant architectural
   assumption, ask the user. Do not guess.
2. **Read** `specs/README.md`, then the relevant milestone in `06-milestones.md`, then only the specs it points to
   (01 architecture/ADRs, 03 DB, 05 schema, 07 tests, 08 trace, 02 risks). Do not read everything.
3. **Check scope.** Anything in CLAUDE.md §2 "Out of Scope" (diagnosis, RAG, multi-agent, EHR, auth/RBAC, etc.), or
   not in the current milestone, stops here: discuss the requirement and its impact before doing anything.
4. **Identify affected components**: which specs, tables, endpoints, pipeline stages, trace events, tests, docs.
5. **Write the spec change** (section 2) and get the user's approval **before** implementation.

## 2. What a spec update must contain

- Functional and non-functional requirements (performance limits, PHI/security implications, logging).
- **Acceptance criteria** with IDs in the existing style (`M3-AC7`); each one testable, with a concrete input and expected result.
- **Edge cases and failure scenarios**, including negative and malicious input (corrupt file, prompt injection, invalid LLM JSON, missing values).
- **Testing strategy**: which test proves each AC, named `test_m3_ac7_<behaviour>`; which synthetic documents are needed.
- Decision + alternatives + trade-offs if it is architectural: add or revise an ADR in `01`. Say what changed and why.
- Bump the `Spec version` line in each file you touch, add a line to the change log in `specs/README.md`, and when the change was a user request, map it in `09-change-traceability.md` (Asked vs Chosen).

Never silently change a spec, DB schema, or ADR. List every spec change in the message that asks for approval.

## 3. Implementing

- One milestone in flight at a time; never implement several milestones together (CLAUDE.md §10).
- Smallest independently verifiable increment: write the failing test for an AC, make it pass, repeat.
- Deviating from a spec mid-implementation: stop, propose the spec change, wait for approval.
- No new dependency without a one-line justification and approval (CLAUDE.md §12).
- Synthetic data only. PHI never in tests output, logs, fixtures or commits.

## 4. Verifying (never claim "works" without evidence)

- Run the relevant pytest suites and show the actual result. Report failures and skipped tests as they are.
- Check every AC of the milestone against a named test. List any AC with no test.
- Measure extraction accuracy on the synthetic dataset when extraction changes (07); do not judge by "looks right".
- Manual dashboard walk-through for UI-visible behaviour; write down the steps and what was seen. If it was not done, say so.

## 5. Definition of Done checklist (from CLAUDE.md §13 and 06)

- [ ] Spec updated and approved
- [ ] Implementation matches the spec
- [ ] Automated tests pass (output shown)
- [ ] Edge cases and negative tests covered
- [ ] Manual dashboard test done, with notes
- [ ] Errors handled and traced (no PHI in logs or traces)
- [ ] Security/PHI note written
- [ ] README/docs and spec change log updated
- [ ] User approval for the milestone

## 6. Communication

- Explain unfamiliar concepts in plain English; for decisions give what, why, alternatives and trade-offs.
- Challenge unnecessary complexity and propose the simpler option.
- Report outcomes faithfully: done and verified, or not done and why.

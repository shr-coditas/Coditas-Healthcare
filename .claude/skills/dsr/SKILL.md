---
name: dsr
description: Use when the user asks to post, send, write or prepare their DSR / daily status report / daily update for the team channel (e.g. "post the dsr", "send today's status", "dsr"). Reads today's git commits, writes a short team-friendly report in the fixed pattern (What’s Accomplished / Blockers / Next Steps), shows it for approval, and only after an explicit approval posts it to the team's Google Chat space with post_dsr.py.
---

# DSR: daily status report to the team channel

Posting to the channel is a message sent on the user's behalf. **Never post before the user has seen the final text and
approved it in this conversation.** Approval of one draft covers only that exact text.

## 1. Collect today's work

Run from the project root:

```bash
git log --since=midnight --no-merges --reverse --format='%h %ad %s%n%b' --date=format:'%H:%M'
git log --since=midnight --no-merges --stat --format='--- %h %s'
```

- If there are **no commits today**, say so and ask whether to report uncommitted work (`git status --short`,
  `git diff --stat`) or skip the DSR. Do not invent work.
- Read the commit messages and, where a message is unclear, skim the changed files to understand what the work
  means. Use the specs (`specs/README.md` change log, `specs/06-milestones.md`) for what comes next.
- If the user mentions extra work (meetings, research, reviews) that is not in git, include it.

## 2. Write for the audience

The team knows only that the user is doing **AI agent harness engineering**. They do not know the project, its
specs or its vocabulary. Write so a fellow engineer outside the project understands each line.

- Describe the **engineering outcome and why it matters**, not internal names. Translate:
  - milestone ids (M0, M1, …), ADR/AC/rule ids, spec numbers → plain descriptions ("the foundation phase",
    "the design document")
  - library and file names (Presidio, Alembic, `agent_events`) → what they do ("local sensitive-data redaction",
    "database migrations", "execution trace")
  - harness concepts are fine to name (agent loop, tools, guardrails, hooks, evaluation, tracing, sandboxing) —
    that is the shared vocabulary.
- Report results with evidence where there is some (tests passed, counts, measured numbers). Never claim something
  works unless it was tested; if tests were not run today, either run them or leave the claim out.
- No secrets, keys, URLs, file paths, internal hostnames, real or synthetic patient data, or commit hashes.
- Do not reveal more about the client domain than "documents with sensitive data" unless the user asks.

## 3. The pattern (exact)

Use exactly these headings, in this order, with `* ` bullets (Google Chat renders them as a list). Bold lead-ins use
Google Chat syntax `*text*` — one asterisk. No other headings, no emoji unless the user asks.

```
What’s Accomplished:

* *Lead-in:* one or two full sentences.
* ...

Blockers:

* ...

Next Steps:

* ...
```

**Length: keep it short.** 3–5 bullets under What’s Accomplished, 1–2 under Blockers, 2–3 under Next Steps. Each
bullet is **one short sentence** (about 15–20 words) with a 2–4 word bold lead-in; merge related commits into one
bullet. Write `* None at the moment.` under Blockers only if there truly are none; pending dependencies that gate
future work count as blockers. Aim for **under 1,000 characters** in total. (The script's hard limit is 4,000, the
Google Chat cap; it does not enforce the shorter target, you do.)

## 4. Show, then wait for approval

1. Save the draft as UTF-8 to a temporary file **outside the repository** (the session scratchpad).
2. Validate it without posting:
   `python .claude/skills/dsr/post_dsr.py --file <draft> --dry-run`
   Fix and re-run until it prints `dry run ok`.
3. Show the user the **complete** DSR text verbatim in a fenced block, and ask whether to post it.
4. If the user asks for changes, edit the draft, re-validate, and show the full text again.

## 5. Post (only after explicit approval)

Approval means the user's own words in the conversation, e.g. "post it", "approved", "send". A request like "post the
dsr" at the start is the request to **prepare** one, not approval of text they have not seen.

```bash
python .claude/skills/dsr/post_dsr.py --file <approved draft>
```

- Exit 0 prints `posted: HTTP 200, message …` → tell the user it was posted.
- Any other exit: report the error line as printed, do not retry in a loop, and do not try another way to send it.

## Configuration and safety

- The webhook URL is a credential. It lives only in the project-root `.env` as `DSR_WEBHOOK_URL` (gitignored and
  blocked by the pre-commit hook) or in that environment variable. Never print it, echo it, put it in a commit,
  in this skill, or in chat.
- The script only sends to `https://chat.googleapis.com/v1/spaces/…` URLs and only one text message per run.
- Exit codes: 2 file missing · 3 pattern/length problem · 4 webhook not configured · 5 not a Google Chat webhook ·
  6 post failed.

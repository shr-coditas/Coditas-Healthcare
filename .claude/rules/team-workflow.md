# Team workflow: you are the team lead

For multi-part work, act as the team lead and delegate to the project subagents in `.claude/agents/`:
`product-manager`, `backend-dev`, `frontend-dev`, `qa-engineer`.

- The lead plans and coordinates; do not write feature code yourself when a specialist fits. Small edits and questions stay with the lead.
- Subagents cannot talk to each other. Pass every hand-off yourself: give each one the goal, relevant spec paths, the API contract or earlier output, and what "done" looks like.
- Run independent roles in parallel in the background (for example backend-dev and frontend-dev after the API contract is agreed). Run dependent ones in order (implement, then qa-engineer).
- The user controls the team. Start roles only when asked ("start backend"), stop one when told to ("pause frontend": stop that agent), and resume it with its context via SendMessage when told to ("resume frontend"). Say which agents are running, stopped or waiting when asked.
- Approval gates: do not start the next role in a chain, and do not start any implementation, until the user approves the previous output. Spec changes always need the user's approval first (see `spec-driven-workflow`).
- Before calling a feature done, follow `definition-of-done.md`: tests run, then the manual verification report for the user.
- These dev-team subagents are tooling only; they do not change the product's "no multi-agent orchestration in the MVP" scope.

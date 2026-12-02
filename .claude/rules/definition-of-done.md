# Definition of Done: manual verification step

Applies to CLAUDE.md §11 ("manually test every milestone") and §13 (Definition of Done).

- When an implementation, feature or milestone is finished and its automated tests have been run, invoke the
  `verify-manually-skill` skill **before** saying the work is done.
- Present its report to the user: current state, file connections, extras added beyond the spec, and manual
  verification steps (synthetic data only).
- Do not call the work "done" until the user has had the chance to run the manual steps, or has said to skip them.
- Skip only for changes with nothing to see or run (docs-only or spec-only edits, typo fixes).
- The skill reports and guides only; any code, spec or schema change it suggests still needs the user's approval.

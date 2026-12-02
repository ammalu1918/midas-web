---
name: sdlc-review
description: "SDLC review: run the specialist review panel on a branch diff and triage findings as tech lead. For sdlc-lead."
---

# SDLC: review panel

Only the `sdlc-lead` agent runs this procedure. If you are a different agent, stop and tell the user to switch to `sdlc-lead` (Tab) first.

Settings live in `.opencode/sdlc.md` (already in your context when a command injected them; otherwise read it first). They are the only configuration.

1. Diff: `git diff <base>...HEAD -- . ':(exclude)openspec'` (base from the settings unless given).
   Note the changed files.
2. Panel: the reviewers of the change's track ("Change tracks"; for **minor**, the "Always"
   reviewers plus the high-risk reviewers if any changed file matches a high-risk path). A minor or
   fix change on a high-risk path gets the **major** panel. Interactive mode with no known track:
   use the "Always" reviewers (+ high-risk ones). `sdlc-gates` lists the reviewers this change
   requires (sensitive paths add the major panel). Launch them IN PARALLEL, each in a fresh session
   (never pass `task_id`). Give each only: the change id (if any), the diff command, the changed
   file list, and the acceptance scenarios. Do not paste the diff itself, and never pass one
   reviewer's findings (or the critic's) to another: each judgement is independent.
3. Triage as tech lead, one line each: accept a finding only if it is real, in scope, and worth fixing
   before merge; reject false positives, duplicates and out-of-scope suggestions with a reason.

Build mode (called from `sdlc-build`): accepted blocker/major findings become rework tasks; record
the accepted and rejected findings for the PR body.

Interactive mode (`/sdlc-review`): present the accepted findings grouped by severity, then the
rejected ones with reasons. Do not change any code.

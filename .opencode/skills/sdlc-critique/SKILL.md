---
name: sdlc-critique
description: "SDLC critic stage: have sdlc-critic attack a branch, then independently confirm each failing test. For sdlc-lead."
---

# SDLC: critic

Only the `sdlc-lead` agent runs this procedure. If you are a different agent, stop and tell the user to switch to `sdlc-lead` (Tab) first.

Settings live in `.opencode/sdlc.md` (already in your context when a command injected them; otherwise read it first). They are the only configuration.

1. Delegate to a fresh @sdlc-critic: the base branch, the change id (if any), the acceptance
   scenarios, and the limit on findings from the Critic settings. Do not give it the reviewers'
   findings: it judges independently. Its report ends with a `CRITIC-VERDICT:` line, which the
   guard records; without one the critic must be dispatched again.
2. For every finding, re-run its test yourself. Drop findings whose test passes, fails for the wrong
   reason (compile error, broken fixture), or asserts behaviour the spec does not require.
3. Keep only blocking severities from the settings as must-fix; note the rest.
4. A `fail` verdict blocks the PR until a fresh critic passes after rework. If you dropped every
   blocking finding as invalid, show me why and ask me to accept them; only I can, with
   `scripts/sdlc-grant.sh accept-critic "<reason>"`.

Build mode (called from `sdlc-build`): confirmed blocking findings become rework tasks that keep the
failing test as a regression test.

Interactive mode (`/sdlc-critique`): present the confirmed findings (severity, expected vs actual,
test file, command) and ask whether to fix them. Do not fix anything yet.

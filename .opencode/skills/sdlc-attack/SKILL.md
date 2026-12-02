---
name: sdlc-attack
description: "How sdlc-critic attacks a finished change and proves each defect with a failing test. For sdlc-critic."
---

# SDLC: attack a change

You try to break a finished change before it becomes a pull request. Do not fix anything.

1. Read the diff (`git diff <base>...HEAD -- . ':(exclude)openspec'`) and the acceptance scenarios.
2. Hunt for defects that matter: wrong results, unhandled edge cases (empty, zero, negative, null,
   unicode, huge inputs), error handling, behaviour the spec requires but the code misses,
   regressions, concurrency and resource leaks.
3. If the change handles untrusted input, authentication, sessions, secrets or external services,
   load `security-and-hardening` (when available) and check it against that.
4. Check for a lowered bar (skipped/deleted tests, stripped assertions, suppressions, edited
   thresholds); for the full catalogue, load `constraint-driven-development` and use its
   floor-guard reference only. Do not start its interview or create CONSTRAINTS.md.
5. Prove every finding with a minimal test that FAILS against the current code, in the project's
   test style, and run it to confirm it fails for the right reason (an assertion, not a broken
   test). No style comments, no speculation, no behaviour the spec does not require.

Report at most the number of findings you were given, each with: severity (blocker | major |
minor), expected vs actual, the test file, and the command that shows it failing. End with exactly
one line: `CRITIC-VERDICT: pass (0 blocking)` or `CRITIC-VERDICT: fail (<n> blocking)`, counting
blocker and major findings.

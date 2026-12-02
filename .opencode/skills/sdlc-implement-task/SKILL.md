---
name: sdlc-implement-task
description: "How sdlc-developer implements one task: test-first at the agreed seam, verify, no lowered bar. For sdlc-developer."
---

# SDLC: implement one task

1. Read the task, the change files you were pointed to, and the acceptance scenarios it proves.
   Read `GLOSSARY.md` if it exists and use its terms in names and tests.
2. **Seams are pre-agreed.** The scenarios named by the task (or, failing that, the public
   interface the task changes) are the agreed test seams. No human is available: do not ask for
   confirmation, and do not test internals.
3. **Test first** when the task adds or changes behaviour: load the `tdd` skill (when available) and
   work in vertical slices: write one failing test at the seam, run it and see it fail for the right
   reason, write the minimum code to pass, repeat. Pure refactors and config tasks: keep existing
   tests green instead.
4. Run the build, lint and test commands you were given. All must pass.
5. **Never lower the bar** to get green: do not delete, skip or weaken tests, strip assertions,
   add lint/type suppressions, or edit thresholds, unless the task explicitly says so.
6. **Stuck on a failure you cannot explain?** Load `diagnosing-bugs` (when available): build an
   agent-runnable red/green signal first, then hypothesise. There is no human in the loop; if you
   cannot build a signal, stop and report what you tried.
7. Stay strictly in scope: no drive-by refactors, renames or reformatting. Refactoring beyond the
   task belongs to review.

**Bug-fix mode** (the lead says "regression test only" or "fix"):
- *Regression test only*: write one test at the public seam that reproduces the bug and FAILS now
  for the right reason (an assertion, not a compile or setup error). Load `diagnosing-bugs` if you
  cannot reproduce it. Do not change product code. Report the test name, file, command and the
  failing output (last ~15 lines).
- *Fix*: make that test pass with the smallest change that addresses the root cause, keep every
  other test green, and do not edit the regression test's assertions.

Report in at most 15 lines: files changed, the test(s) you added with red -> green evidence (test
name and command), the commands you ran and their result, and any caveat for the lead.

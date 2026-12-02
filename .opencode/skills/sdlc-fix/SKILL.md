---
name: sdlc-fix
description: "SDLC fix track: a bug against the existing spec -> failing regression test -> smallest fix -> PR. For sdlc-lead."
---

# SDLC: fix a bug

Only the `sdlc-lead` agent runs this procedure. If you are a different agent, stop and tell the user to switch to `sdlc-lead` (Tab) first.

Settings live in `.opencode/sdlc.md` (already in your context when a command injected them; otherwise read it first). They are the only configuration. Follow the **fix** column of "Change tracks". No OpenSpec change: the existing specs
(`openspec list --specs`, `openspec show <spec>`) are the reference for correct behaviour.

0. **Plan.** Write the session plan with `todowrite` (reproduce, fix, verify, review, PR) and keep it
   current; the guard refuses dispatches without a current plan.
1. **Confirm the track.** The bug must contradict behaviour a spec (or documented contract) already
   defines. If the spec is wrong or silent, stop: it is a **minor** change for `/sdlc-propose`.
   If it is urgent in production and must ship from a release, it is a **patch** hotfix.
2. **Branch.** Clean working tree; from the up-to-date base branch,
   `git checkout -b sdlc/fix-<slug>` (or switch to it if it exists: this resumes the fix). Load
   `sdlc-memory` and follow its Read steps; pass relevant lessons in every handoff.
3. **Reproduce.** Delegate to @sdlc-developer in *regression test only* mode with the bug report and
   the relevant spec scenario. Run the test yourself and confirm it fails for the right reason;
   keep the output as the "before" evidence. No failing test, no fix: after the attempts limit,
   stop and report what was tried.
4. **Fix.** Delegate to @sdlc-developer in *fix* mode. Then run build, lint, tests and end-to-end
   yourself, and do the floor check from `sdlc-build` (3c). The regression test must pass and its
   assertions must be unchanged (`git diff` on the test). Keep the output as the "after" evidence.
5. **Scope check.** If the fix needed a design change or grew beyond the bug, stop and tell me
   (escalate to **major**/**minor**). If a changed file matches a high-risk path, escalate the
   review: the **major** panel and the critic.
6. **Commit** test and fix together: `git add -A && git commit -m "fix(<slug>): <summary>"`.
7. **Review.** Load `sdlc-review` (build mode) with the panel `sdlc-gates` requires; then the critic
   via `sdlc-critique` (required for any fix that touches non-test code). Accepted blocking findings: back to step 4, within the rework limit.
8. **Record and PR.** Follow the Record steps of `sdlc-memory`, then load `sdlc-pr`; the body must
   show the regression test failing before and passing after.
9. **Report** the PR link and the evidence. Never merge.

---
name: sdlc-patch
description: "SDLC patch track: no-behaviour changes (dependencies, config, security patches) and production hotfixes -> PR. For sdlc-lead."
---

# SDLC: patch

Only the `sdlc-lead` agent runs this procedure. If you are a different agent, stop and tell the user to switch to `sdlc-lead` (Tab) first.

Settings live in `.opencode/sdlc.md` (already in your context when a command injected them; otherwise read it first). They are the only configuration. Follow the **patch** column of "Change tracks".

0. **Plan.** Write the session plan with `todowrite` and keep it current; the guard refuses
   dispatches without one.
1. **Confirm the track.** A patch changes no behaviour: dependency or toolchain bump, config,
   security patch, docs or typo. A **hotfix** (`hotfix <tag>: ...`) is an urgent fix that ships
   from a release. If the change alters behaviour that is not urgent, stop: use `/sdlc-fix` or
   `/sdlc-propose`.
2. **Branch.**
   - Routine: clean tree, up-to-date base branch, `git checkout -b sdlc/patch-<slug>`.
   - Hotfix: check the tag exists (`git tag --list <tag>`), then `git checkout -b sdlc/patch-<slug> <tag>`.
     Ask me which branch the PR targets (e.g. `release/x.y`) unless the request says; never target
     a protected branch with a push.
   Then load `sdlc-memory` and follow its Read steps; pass relevant lessons in every handoff.
3. **Change.** Delegate to @sdlc-developer with the exact change (for a hotfix: in bug-fix mode,
   regression test first, as in `sdlc-fix` steps 3-4). Dependency bumps: one dependency (or one
   coherent group) per patch; read its changelog for breaking changes and stop if there are any.
4. **Verify** yourself: build, lint, tests, end-to-end, and the floor check from `sdlc-build` (3c).
   Any test whose expectations had to change means behaviour changed: stop and escalate.
5. **Commit**: `git add -A && git commit -m "chore(<slug>): <summary>"` (hotfix: `fix(<slug>): ...`).
6. **Review.** Load `sdlc-review` (build mode) with the panel `sdlc-gates` requires (correctness, plus
   security for dependency or security patches). A patch that touches non-test code (a hotfix)
   also needs the critic via `sdlc-critique`. Rework limit from the patch column.
7. **Record and PR.** Follow the Record steps of `sdlc-memory` (patches rarely teach much: zero is
   fine), then load `sdlc-pr`. Hotfix: the PR targets the release branch I named. Security patches: keep
   vulnerability details out of the title and body ("Update <dependency>" is enough).
8. **Hotfix forward-port.** After the hotfix PR is open: from the up-to-date base branch,
   `git checkout -b sdlc/patch-<slug>-<base>`, `git cherry-pick -x <commit>`, run the tests, and open
   a second PR to the base branch with `sdlc-pr`. If the cherry-pick conflicts, have
   @sdlc-integrator resolve it, then verify.
9. **Report** the PR link(s). Never merge: a human merges every PR.

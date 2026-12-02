---
name: sdlc-build
description: "SDLC build phase: implement an approved OpenSpec change task by task, verify, review, open a PR. For sdlc-lead."
---

# SDLC: build a change

Only the `sdlc-lead` agent runs this procedure. If you are a different agent, stop and tell the user to switch to `sdlc-lead` (Tab) first.

Settings live in `.opencode/sdlc.md` (already in your context when a command injected them; otherwise read it first). They are the only configuration. Work autonomously; stop only where a step or a limit in the settings says so.
`<id>` is the change id; `<base>` the base branch from the settings.

1. **Branch.** The working tree must be clean. If `sdlc/<id>` exists, switch to it (this resumes
   the build); otherwise create it from the up-to-date base branch.
2. **Read memory and the change.** Load `sdlc-memory` and follow its Read steps; pass relevant
   lessons in every handoff below. Then read `openspec/changes/<id>/` (proposal, design, tasks, specs). Run
   `openspec validate <id> --strict` and stop if it fails. The track is in the first line of
   tasks.md (`<!-- sdlc-track: ... -->`; **minor** if absent). Use that track's column of the
   "Change tracks" table for limits, QA, reviewers, critic and PR from here on, and escalate if a
   changed file matches a high-risk path.
3. **Implement each unchecked task in tasks.md, in order:**
   a. Delegate to @sdlc-developer, naming the task as `Task N.M` (the guard requires it): the task
      text, the change files to read, the acceptance scenarios the task proves, and the
      build/lint/test commands. One task per fresh session; a retry is a new dispatch.
   b. Verify yourself: run build, lint and tests, each exactly as written in the settings (no pipes
      or extra flags), so the guard records them. On failure, send the last ~40 relevant lines back
      to a fresh @sdlc-developer, up to the attempts limit; the guard refuses dispatches past it.
   c. Floor check: in `git diff` look for a lowered bar: deleted or newly skipped tests, removed
      assertions, new suppressions (e.g. `t.Skip`, `//nolint`, `.skip(`, `eslint-disable`,
      `@ts-ignore`, `# noqa`, `pytest.mark.skip`), or edited thresholds. Treat any the task does
      not explicitly call for as a failed attempt. The guard also refuses such commits; only a task
      that explicitly requires it may carry `SDLC-FLOOR-OK: <reason>` in the commit message.
   d. Tick the box (`- [ ]` -> `- [x]`) and commit: `git add -A && git commit -m "<id>: <N.M> <title>"`.
4. **Verify the whole change.** Run build, lint, tests and the end-to-end command. Then run
   @sdlc-qa as the track says (it may be needed only for scenarios that lack a passing test).
   Unmet scenarios or failures become rework tasks (step 7).
5. **Review.** Load the `sdlc-review` skill and follow it in build mode.
6. **Critic**, when the track or the Critic setting calls for it (run `sdlc-gates`: it lists what this
   change requires, including a critic for any change that touches non-test code): load the
   `sdlc-critique` skill and follow it in build mode.
7. **Rework.** Accepted blocking findings become tasks appended to tasks.md under
   `## N. Rework: <source> findings (cycle k)`, including the critic's failing test to keep as a
   regression test. Commit, then go back to step 3. Respect the rework-cycle limit.
8. **Archive and record.** `openspec archive <id> --yes`, then commit `<id>: archive`. Then follow the
   Record steps of `sdlc-memory`.
9. **Pull request.** Load the `sdlc-pr` skill and follow it.
10. **Report** the PR link, what was verified, and anything that needs my attention. Never merge:
    a human merges the PR on GitHub.

If the guard refuses a call (`SDLC-GUARD: ...`), do what it says or stop and report; never work
around it. Limits are raised only by the user (`scripts/sdlc-grant.sh`).

Cost: if your context is getting long after several tasks, commit, report progress, and tell me to
continue with `/sdlc-build <id>` in a new session: all state is in the branch and tasks.md.

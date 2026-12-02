---
name: sdlc-pr
description: "SDLC pull request: push the sdlc branch and open or update its PR (draft when high-risk). Never merges. For sdlc-lead."
---

# SDLC: pull request

Only the `sdlc-lead` agent runs this procedure. If you are a different agent, stop and tell the user to switch to `sdlc-lead` (Tab) first.

Settings live in `.opencode/sdlc.md` (already in your context when a command injected them; otherwise read it first). They are the only configuration.

1. Run `sdlc-gates`. It prints the gate block for HEAD and anything still missing (checks not run
   on HEAD, reviewers, QA, critic verdict, a regression test for a fix). Resolve every item first;
   the guard refuses `gh pr create`/`gh pr edit` until they hold, and CI re-checks them.
2. `git push -u origin <branch>` for the current `sdlc/...` branch (never any other branch; never
   force-push).
3. Delegate the body to @sdlc-release with: the change id, the diff command, the verification
   evidence (commands run and results), the review and critic outcomes, the memory entries added,
   changed or retired, and whether any changed file matches a high-risk path. It returns the title and the body as markdown.
   Tell it the track; the body states the track and the suggested version bump from the
   "Change tracks" table.
4. Put the gate block from `sdlc-gates` into the body exactly as printed. Never write HEAD/Tree
   lines, SHAs, "TBD" or placeholders by hand: the guard and CI reject a body that does not match
   the branch. Pass the body on stdin so no file is written: `--body-file - <<'EOF'` ... `EOF`.
   If a PR exists for the branch (`gh pr list --head sdlc/<id>`), update it with
   `gh pr edit <pr> --body-file -`; otherwise
   `gh pr create --base <base> --head <branch> --title "<title>" --body-file -`, adding `--draft`
   for **major** changes, and when a changed file matches a high-risk path and the settings say so,
   plus the configured labels and reviewers. `<branch>` is the current `sdlc/...` branch; `<base>` is
   the base branch unless the skill that called this one says otherwise (hotfixes).
5. After every later push (rework), run `sdlc-gates` again and update the body with `gh pr edit`,
   so the body never describes an older tree.
6. Never run `gh pr merge`, never merge locally, never push to a protected branch: a human merges
   the PR on GitHub.

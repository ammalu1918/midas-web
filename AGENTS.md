<!-- sdlc-harness:begin -->
## SDLC pipeline (opencode)

Changes can be built by an agent team inside opencode: switch to the `sdlc-lead` agent and use
`/sdlc-grill <idea>`, `/sdlc-propose major|minor: <request>`, `/sdlc-build <change-id>`,
`/sdlc-fix <bug>`, `/sdlc-patch <change>`, `/sdlc-run <request>`, `/sdlc-status`, `/sdlc-review`,
`/sdlc-critique`, `/sdlc-approve <pr>`. Every change follows one track (major, minor, fix, patch):
see "Change tracks" in `.opencode/sdlc.md`.

- Pipeline settings (build/test/e2e commands, limits, reviewers, high-risk paths): `.opencode/sdlc.md`.
- How each stage works: the `sdlc-*` skills in `.opencode/skills/` (edit them to change the process;
  `.opencode/skills/README.md` lists which agent uses which skill). Rules every agent needs belong
  in this file.
- Work happens on `sdlc/<change-id>` branches and arrives as a pull request. Agents never merge;
  a human merges the PR on GitHub.
- Needs: opencode, git, gh, the project toolchain, and the openspec CLI for proposals.
<!-- sdlc-harness:end -->

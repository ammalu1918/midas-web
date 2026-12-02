---
description: "Mark a reviewed draft PR ready for review (never merges)"
agent: sdlc-lead
---
I have reviewed and approve: $ARGUMENTS (a PR number, URL, or change id; for a change id use
the PR whose head is `sdlc/<id>`).

Run `gh pr ready <pr>` and show `gh pr view <pr>`. Do not merge: merging into the base branch is
a manual step on GitHub.

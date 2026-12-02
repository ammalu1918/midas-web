---
description: "Implement an approved OpenSpec change end to end and open a PR (never merges)"
agent: sdlc-lead
---
Settings:

!`cat .opencode/sdlc.md`

Repository state:

!`git status --short --branch; echo; git branch --list 'sdlc/*'`

Load the `sdlc-build` skill and follow it for change `$ARGUMENTS`. Never merge: a human merges the
PR on GitHub.

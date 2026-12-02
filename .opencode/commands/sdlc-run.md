---
description: "Any request: pick the track, then run it end to end (pauses for your approvals)"
agent: sdlc-lead
---
Settings:

!`cat .opencode/sdlc.md`

Run the full pipeline for this request:

$ARGUMENTS

First classify it with the "Change tracks" rules and ask me to confirm the track. Then:
- **major** or **minor**: load the `sdlc-propose` skill and follow it, including waiting for my
  approval; once approved, load the `sdlc-build` skill and follow it for the new change id,
  through opening the pull request.
- **fix**: load and follow `sdlc-fix`. **patch**: load and follow `sdlc-patch`.

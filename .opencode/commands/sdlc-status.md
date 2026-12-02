---
description: "Show in-flight SDLC changes, branches and PRs"
agent: sdlc-lead
---
Branches and working tree:

!`git status --short --branch; echo; git branch --list 'sdlc/*'`

OpenSpec changes:

!`openspec list 2>/dev/null || echo "(openspec CLI not installed)"`

Task progress:

!`for f in openspec/changes/*/tasks.md; do [ -f "$f" ] || continue; d=$(basename "$(dirname "$f")"); echo "$d: $(grep -c '^\s*- \[x\]' "$f") done / $(grep -c '^\s*- \[[ x]\]' "$f") total"; done`

Open pull requests from sdlc branches:

!`gh pr list --state open --json number,title,headRefName,isDraft,url -q '.[] | select(.headRefName | startswith("sdlc/")) | "#\(.number) \(if .isDraft then "[draft] " else "" end)\(.title) (\(.headRefName)) \(.url)"' 2>/dev/null || echo "(gh not available)"`

Summarise where each change is, its track (first line of tasks.md, or `fix`/`patch` from the
branch name), and the next action (continue with /sdlc-build <id>, /sdlc-fix or /sdlc-patch,
review the PR, mark a draft ready with /sdlc-approve). Do not load any skill for this. $ARGUMENTS

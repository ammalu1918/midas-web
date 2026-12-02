---
name: sdlc-propose
description: "SDLC proposal phase (major and minor tracks): turn a request into a validated, approved OpenSpec change. For sdlc-lead."
---

# SDLC: propose a change

Only the `sdlc-lead` agent runs this procedure. If you are a different agent, stop and tell the user to switch to `sdlc-lead` (Tab) first.

Settings live in `.opencode/sdlc.md` (already in your context when a command injected them; otherwise read it first). They are the only configuration.

1. Start from an up-to-date base branch with a clean working tree (`git status`; `git checkout <base>`;
   `git pull --ff-only`). If `openspec/` does not exist, run
   `openspec init --tools none --no-animation --scope project .`
2. **Track.** The request may start with `major:` or `minor:`. Otherwise classify it with the
   "Change tracks" rules, state the track and a one-line reason, and ask me to confirm. If it is
   really a **fix** or **patch**, say so and stop: it belongs in `/sdlc-fix` or `/sdlc-patch`.
3. **Clarify.** If this session already holds a brief from `/sdlc-grill`, use its decisions as given;
   do not re-ask them. **major** without a brief: load the `grilling` skill and grill me first (when
   it is not installed, ask your questions in numbered rounds, each with a recommended answer).
   **minor**: if the request is ambiguous in a way that changes scope, ask at most three numbered
   questions, each with your recommended answer, and wait.
4. Choose a short kebab-case change id and run `openspec new change <id>`.
5. Delegate in order, following `openspec status --change <id>` and
   `openspec instructions <artifact> --change <id>`: @sdlc-pm writes proposal.md and the delta specs;
   then @sdlc-architect writes design.md and tasks.md. Tell both the track. **major**: design.md is
   required, and one-way decisions are recorded as ADRs. **minor**: design.md only if warranted.
   Give each the request, the brief (if any) and the change id; not the whole conversation.
6. Make the first line of tasks.md `<!-- sdlc-track: <track> -->` so the build knows the track.
7. Run `openspec validate <id> --strict`; send every error back to its author.
8. Show me the track, the proposal, every scenario, the task list (and for **major** the design and
   ADRs), and any assumptions. Ask for approval and wait.
9. When I approve: `git checkout -b sdlc/<id>`, commit only `openspec/changes/<id>` (plus any
   GLOSSARY.md / docs/adr changes the authors made) with message `<id>: proposal`, and tell me to
   run `/sdlc-build <id>`.

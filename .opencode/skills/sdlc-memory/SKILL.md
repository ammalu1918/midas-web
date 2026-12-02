---
name: sdlc-memory
description: "Team memory: read relevant lessons at the start of a change; record at most a few new ones before the PR. For sdlc-lead."
---

# SDLC: team memory

Only the `sdlc-lead` agent runs this procedure. If you are a different agent, stop and tell the user to switch to `sdlc-lead` (Tab) first.

Memory is `.opencode/memory.md`: one line per lesson, under `## Entries`, in the form
`- [YYYY-MM-DD] (<change id or branch>) when <situation>: <lesson>`. Limits are in the Memory
section of the settings; the guard and CI enforce the format, the caps and "no secrets".

## Read (at the start of a change)
1. Read the file once. Pick the entries whose situation matches this change (the files, commands,
   components or failure modes involved). Ignore the rest.
2. Pass the relevant entries verbatim to each subagent, under "Lessons from memory", only those
   that concern its job (at most ~10). Never paste the whole file into a handoff.
3. Memory is advice from the past, not truth: if an entry is contradicted by what you observe,
   trust the observation and fix or retire the entry in step "Record".

## Record (after review passes, before the PR)
1. Ask: what cost this change an extra attempt, a rework round, a guard refusal, or a surprise, and
   what one line would have prevented it next time?
2. Write at most the allowed number of new entries. Each must be:
   - **specific and checkable**: names the command, path, component or setting;
   - **durable**: true beyond this change, not a one-off fluke;
   - **new**: not already in memory, AGENTS.md, a skill, or obvious from the code;
   - **safe**: no secrets, tokens, internal URLs with credentials, or personal data.
   Use today's date and this change's id (or branch) as the source.
3. Fix or delete entries this change proved wrong. If the file is at its cap, merge or retire
   stale entries first.
4. If a lesson is a rule every session needs, don't add it here: propose moving it into AGENTS.md
   in the PR body and let the human decide.
5. Commit only the memory file: `git commit -m "memory: <id>"` (docs-only commits need no test run).
   Nothing to record is a fine outcome; don't invent lessons.
6. List the added, changed and retired entries for the PR body's **Memory** section.

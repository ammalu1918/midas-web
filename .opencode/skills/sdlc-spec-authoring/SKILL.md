---
name: sdlc-spec-authoring
description: "How to write OpenSpec proposals, delta specs, design.md and tasks.md for this pipeline. For sdlc-pm and sdlc-architect."
---

# SDLC: authoring an OpenSpec change

Ground yourself first: `openspec list --specs`, `openspec show <spec>` for the specs you touch, and
`GLOSSARY.md` / `docs/adr/` if they exist. Use the glossary's terms exactly.

## Product manager (proposal.md, delta specs)
- Follow `openspec instructions <artifact> --change <id>`.
- Every requirement uses SHALL/MUST and has at least one `#### Scenario:` with `- **WHEN**` /
  `- **THEN**`. Scenarios are observable behaviour at a public interface (an HTTP call, a CLI run, an
  exported function), never internals: they become the test seams.
- Keep scope tight to what was asked; list everything else under out of scope.
- If you introduce or sharpen a domain term, load the `domain-modeling` skill (when available) and
  record it in GLOSSARY.md.

## Architect (design.md, tasks.md)
- design.md only when the change warrants it (new component, cross-cutting change, migration,
  security or performance trade-off). If the change adds or alters a public interface (endpoint,
  exported API, message format), load `api-and-interface-design`; for module boundaries and seams,
  load `codebase-design` (when available). Record hard-to-reverse decisions as ADRs via
  `domain-modeling`.
- tasks.md: `## N. <group>` headings and `- [ ] N.M <task>` items. Each task is small, ordered,
  independently verifiable, names the files it touches, and names the scenario(s) it proves (its
  test seam). Tests are written with the code, never deferred to a later task.
- Keep independent work in separate tasks that touch different files.

Only write inside `openspec/changes/<id>/`, plus `GLOSSARY.md` and `docs/adr/`. Never change source code.

# Skills

The SDLC pipeline is skill-based: the `sdlc-*` agents are thin roles, and the procedures they
follow are the `sdlc-*` skills here. To change how the team works, edit a SKILL.md and commit it.

Each agent can load only the managed skills listed for it below (`permission.skill` in its agent
file), so other agents don't spend tokens on skill descriptions they never use. Skills you add
yourself are visible to every agent.

| Agent | Skills |
|---|---|
| `sdlc-lead` | `sdlc-propose`, `sdlc-build`, `sdlc-fix`, `sdlc-patch`, `sdlc-review`, `sdlc-critique`, `sdlc-pr`, `sdlc-memory`, `grilling`, `domain-modeling` |
| `sdlc-pm` | `sdlc-spec-authoring`, `domain-modeling` |
| `sdlc-architect` | `sdlc-spec-authoring`, `domain-modeling`, `api-and-interface-design`, `codebase-design` |
| `sdlc-developer` | `sdlc-implement-task`, `tdd`, `codebase-design`, `diagnosing-bugs` |
| `sdlc-integrator` | `diagnosing-bugs` |
| `sdlc-qa` | (none) |
| `sdlc-critic` | `sdlc-attack`, `security-and-hardening`, `constraint-driven-development` |
| `sdlc-reviewer-correctness` | `sdlc-code-review` |
| `sdlc-reviewer-security` | `sdlc-code-review`, `security-and-hardening` |
| `sdlc-reviewer-tests` | `sdlc-code-review`, `tdd` |
| `sdlc-reviewer-performance` | `sdlc-code-review` |
| `sdlc-reviewer-architecture` | `sdlc-code-review`, `codebase-design`, `api-and-interface-design` |
| `sdlc-release` | `pr`, `domain-modeling` |

## Third-party skills (MIT)

Vendored unmodified (minus Codex-only `agents/` files); each folder carries its LICENSE.

- `api-and-interface-design`, `constraint-driven-development`, `security-and-hardening`: https://github.com/addyosmani/agent-skills @ `e997ac5b9a74`
- `grilling`, `tdd`, `codebase-design`, `diagnosing-bugs`, `domain-modeling`, `pr`: https://github.com/mattpocock/skills @ `6f7f7831a625`

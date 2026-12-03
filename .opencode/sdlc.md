# SDLC settings

Read by the `sdlc-lead` agent and the `/sdlc-*` commands. Edit freely; this file is the single
source of truth for the pipeline (no other tool or config is involved).

## Branches
- Base branch: `main`. Work branches: `sdlc/<change-id>`, created from the base branch.
- Protected (never merged, pushed to, or rebased by agents; a human merges the PR on GitHub):
  `main`

## Commands (run from the repository root)
- Build: make build
- Lint: make lint
- Tests: make test
- End-to-end: uv run --project backend pytest backend/tests/test_e2e_smoke.py

A task is done only when build, lint and tests pass. The change is ready for a PR only when the
end-to-end suite also passes.

## Cost profile: lean
Every agent session costs tokens, and each one re-reads its context, so:
- Delegate one task per session and give subagents only what they need: task text, file paths,
  commands. Never paste whole files or full logs; quote the last ~40 relevant lines.
- Ask every subagent for a final report of at most 15 lines.
- Use one opencode session per change. If a build gets long, stop after a few tasks and resume
  with `/sdlc-build <id>` in a new session: state is in the branch and tasks.md, not in the chat.

## Limits (minor and fix tracks; major and patch: see Change tracks)
- Attempts per task: 2 (then stop and report)
- Rework cycles from review/critic findings: 1 (then stop and report)

## QA (minor track)
- Run `sdlc-qa`: only for acceptance scenarios that no passing automated test covers (list the test that covers each scenario; skip QA when all are covered).

## Review panel (minor track; other tracks: see Change tracks)
- Always: `sdlc-reviewer-correctness`
- Also when a changed file matches a high-risk path: `sdlc-reviewer-security`, `sdlc-reviewer-tests`
- Accept a finding only if it is real, in scope, and worth fixing before merge; blocker/major
  findings that are accepted become rework tasks.

## Critic (minor track; other tracks: see Change tracks)
- Run `sdlc-critic`: for every change that touches non-test code, and always on high-risk paths (docs/config-only changes skip it).
- At most 5 findings; blocking severities: blocker, major.
- Every finding must come with a test that fails; re-run it yourself before accepting it.

## High-risk paths
A change touching any of these opens as a **draft** PR and is called out in the PR body:
- `*auth*`
- `*login*`
- `*session*`
- `*permission*`
- `*acl*`
- `*rbac*`
- `*payment*`
- `*billing*`
- `*invoice*`
- `*stripe*`
- `*migration*`
- `*migrations/*`
- `*.sql`
- `*schema*`
- `*.tf`
- `*.tfvars`
- `infra/*`
- `terraform/*`
- `k8s/*`
- `helm/*`
- `*Dockerfile*`
- `docker-compose*`
- `.github/workflows/*`
- `.gitlab-ci*`
- `*secret*`
- `*.pem`
- `*.key`
- `*crypto*`
- `*security*`

## Change tracks
Every change follows exactly one track. At the start, the lead proposes the track with a one-line
reason and asks you to confirm it; you can also name it (`/sdlc-propose major: ...`).

| If the change... | Track |
|---|---|
| adds a capability, adds or breaks a public contract (API, message format, CLI flags), migrates data, or spans several components | **major** |
| adds behaviour within the existing design (a field, option, endpoint variant; about 1-5 tasks) | **minor** |
| makes the code differ from what the spec already says | **fix** |
| changes no behaviour (dependency bump, config, security patch, typo), or is an urgent production hotfix | **patch** |

Escalation (always toward more scrutiny, never less):
- A "bug" where the spec is wrong or silent is a spec change: **minor**.
- A minor or fix change that touches a high-risk path also gets the major track's review panel and critic.
- A patch that turns out to change behaviour becomes a **fix** (or **minor**).
- If a fix uncovers a design problem, stop and propose a separate **major** change; do not grow the fix.

| | major | minor | fix | patch |
|---|---|---|---|---|
| Start with | `/sdlc-grill`, then `/sdlc-propose major: ...` | `/sdlc-propose minor: ...` | `/sdlc-fix ...` | `/sdlc-patch ...` (`/sdlc-patch hotfix <tag>: ...`) |
| Spec | OpenSpec change + design.md + ADRs for one-way decisions | OpenSpec change; design.md only if warranted | none; the existing spec is the reference | none |
| Your approval before code | proposal and design | proposal | - | - |
| Build | task loop, test first | task loop, test first | failing regression test first, then the smallest fix | the change, then the full suite |
| QA agent | every change | only scenarios no passing test covers | - | - |
| Reviewers | correctness, security, tests, architecture | correctness (+ security, tests on high-risk paths) | correctness | correctness (+ security for dependency or security patches) |
| Critic | every change | every change touching non-test code | every change touching non-test code | only if it touches non-test code (e.g. a hotfix) |
| Attempts per task / rework cycles | 3 / 2 | 2 / 1 | 2 / 1 | 1 / 0 |
| PR | draft until you mark it ready; release notes; feature flag if user-facing | ready for review | ready for review, with before/after evidence | ready for review; hotfix: also a cherry-pick PR to the base branch |
| Branch | `sdlc/<id>` | `sdlc/<id>` | `sdlc/fix-<slug>` | `sdlc/patch-<slug>` (hotfix: from the release tag) |
| Suggested version bump | minor (major if it breaks a contract) | minor | patch | patch |

On every track: build, lint, tests and end-to-end must pass; tests are never skipped, deleted or
weakened; every fix leaves a regression test; a human merges every PR. These rules are enforced by
the `sdlc-guard` plugin and the `sdlc-gates` CI check (see "Enforced settings"), not only described:
a change on a high-risk or sensitive path gets the major panel and the critic whatever its track. Security patches keep
vulnerability details out of the PR title and body until a fix is released.

## Memory
- Team memory is `.opencode/memory.md`: one-line lessons from earlier changes, reviewed like code.
- The lead reads it at the start of every change (skill `sdlc-memory`) and passes only the relevant
  lines to each subagent.
- Before the PR, the lead adds at most 3 new lessons in the same branch, so a lesson
  enters memory only when a human merges the PR. At most 100 entries; retire or
  merge stale ones first. No secrets.
- A lesson every session needs belongs in AGENTS.md instead; the lead proposes the move in the PR.

## Enforced settings
The `sdlc-guard` opencode plugin and the `sdlc-gates` CI check read this block; it is what is
actually enforced, so keep it in step with the sections above and keep it valid JSON. `sensitive`
paths are treated as high-risk even when the list above misses them. `mode: "uniform"` gives every
change the major panel, the critic and QA. Agents cannot edit this file.

```json sdlc-guard
{
  "base": "main",
  "protected": ["main"],
  "commands": {
  "build": ["make build"],
  "lint": "make lint",
  "test": "make test",
  "e2e": "uv run --project backend pytest backend/tests/test_e2e_smoke.py"
},
  "high_risk": ["*auth*", "*login*", "*session*", "*permission*", "*acl*", "*rbac*", "*payment*", "*billing*", "*invoice*", "*stripe*", "*migration*", "*migrations/*", "*.sql", "*schema*", "*.tf", "*.tfvars", "infra/*", "terraform/*", "k8s/*", "helm/*", "*Dockerfile*", "docker-compose*", ".github/workflows/*", ".gitlab-ci*", "*secret*", "*.pem", "*.key", "*crypto*", "*security*"],
  "mode": "tracks",
  "critic": "code",
  "tracks": {
    "major": {
      "attempts": 3,
      "rework": 2,
      "reviewers": ["correctness", "security", "tests", "architecture"],
      "qa": true
    },
    "minor": {
      "attempts": 2,
      "rework": 1,
      "reviewers": ["correctness"],
      "high_risk_reviewers": ["security", "tests"],
      "qa": false
    },
    "fix": {
      "attempts": 2,
      "rework": 1,
      "reviewers": ["correctness"]
    },
    "patch": {
      "attempts": 1,
      "rework": 0,
      "reviewers": ["correctness"],
      "dependency_reviewers": ["security"]
    }
  },
  "sensitive": ["*auth*", "*crypto*", "*secret*", "*password*", "*token*", "**/migrations/**", "*.sql", "*.proto", "**/openapi*.yaml", "**/openapi*.yml", "**/openapi*.json", "*.tf", "k8s/**", "helm/**", "Dockerfile", ".github/workflows/**"],
  "memory": {
    "file": ".opencode/memory.md",
    "max_entries": 100,
    "max_new_per_change": 3
  }
}
```

## Pull requests
- Open with `gh pr create`; update an existing PR with `gh pr edit` instead of opening another.
- Labels: (none). Reviewers: (none).
- Never run `gh pr merge` or merge locally: merging is always a manual step on GitHub.
- The body must contain the gate block printed by `sdlc-gates`, unchanged. Make `sdlc-gates` a
  required status check in branch protection so CI enforces it at merge time.

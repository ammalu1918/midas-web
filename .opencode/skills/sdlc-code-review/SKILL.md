---
name: sdlc-code-review
description: "Review protocol for the sdlc-reviewer-* panel: scope, severities, lowered-bar checks, report format."
---

# SDLC: code review protocol

- Review only the diff you are pointed to (run the command you were given), through your own focus
  area; other specialists cover the rest. Read surrounding code only as needed to judge the diff.
- Severity: **blocker** (must fix before merge: bugs, security holes, data loss, broken contract),
  **major** (should fix before merge), **minor** (worth fixing, not blocking), **nit** (optional).
- Always flag a lowered bar, whatever your focus: deleted or skipped tests, removed assertions, new
  lint/type suppressions, edited thresholds, stubs left unimplemented.
- Judge against the acceptance scenarios and the project's conventions, not personal taste. No
  speculative findings: each one names the file and line and says what goes wrong.
- At most 8 findings, most severe first. If there are none, say "No findings" and stop.

Report each finding on one line: `severity | file:line | issue | concrete suggestion`.
Do not modify anything.

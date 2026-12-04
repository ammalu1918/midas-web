# weekly-report Specification

## Purpose

Requesting, reusing and reading the weekly top-picks report produced by the midas agent.

## Requirements

### Requirement: Weekly top-10 report
The system SHALL, on request, obtain the top stocks for the current week by sending the A2A agent a
`top-picks` request with `as_of` = Monday of the current ISO week (UTC) and the chosen settings
(`shortlist` = 10 and no agent team by default; see report-settings), and SHALL return the markdown
report.

#### Scenario: Request starts a job
- **WHEN** a signed-in user calls `POST /api/reports/weekly` and no report exists for this week
- **THEN** the response is 202 with a job `{id, status}` and the agent received `shortlist: 10` and this week's Monday as `as_of`

#### Scenario: Job completes
- **WHEN** the agent task reaches `completed`
- **THEN** `GET /api/jobs/{id}` returns `status: "completed"` and `report.markdown` equal to the `weekly-report` artifact text

#### Scenario: Cached per week
- **WHEN** a report for the same week and settings already completed (saved before a restart or not), or
  a job for it is running
- **THEN** `POST /api/reports/weekly` returns the existing job and makes no new A2A `message/send`

#### Scenario: Agent unavailable or failed
- **WHEN** a request cannot be submitted (A2A server unreachable or 401), status checks keep failing
  for five minutes, or the task ends `failed`
- **THEN** the job reports `status: "failed"` with a generic message and no token or internal detail

### Requirement: Weekly report page
The frontend SHALL let a signed-in user request the weekly report, show progress while it runs, and render the markdown safely.

#### Scenario: Viewing the report
- **WHEN** a signed-in user opens the weekly page and requests the report
- **THEN** a progress state shows while the job runs and the markdown report renders when it completes, without executing embedded HTML

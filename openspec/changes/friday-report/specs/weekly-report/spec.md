## MODIFIED Requirements

### Requirement: Weekly top-10 report
The system SHALL, on request, obtain the top stocks for the last completed week by sending the A2A
agent a `top-picks` request with `as_of` = the last Friday before the current date (UTC) and the
chosen settings (`shortlist` = 10 and no agent team by default; see report-settings), and SHALL
return the markdown report.

#### Scenario: Request starts a job
- **WHEN** a signed-in user calls `POST /api/reports/weekly` and no report exists for that Friday
- **THEN** the response is 202 with a job `{id, status}` and the agent received `shortlist: 10` and that Friday as `as_of`

#### Scenario: Date through the following week
- **WHEN** the request is made from Saturday 2026-12-05 to Friday 2026-12-11 (UTC)
- **THEN** `as_of` is 2026-12-04

#### Scenario: Job completes
- **WHEN** the agent task reaches `completed`
- **THEN** `GET /api/jobs/{id}` returns `status: "completed"` and `report.markdown` equal to the `weekly-report` artifact text

#### Scenario: Cached per week
- **WHEN** a report for the same date and settings already completed (saved before a restart or not), or
  a job for it is running
- **THEN** `POST /api/reports/weekly` returns the existing job and makes no new A2A `message/send`

#### Scenario: Agent unavailable or failed
- **WHEN** a request cannot be submitted (A2A server unreachable or 401), status checks keep failing
  for five minutes, or the task ends `failed`
- **THEN** the job reports `status: "failed"` with a generic message and no token or internal detail

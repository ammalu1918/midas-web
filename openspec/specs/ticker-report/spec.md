# ticker-report Specification

## Purpose

Requesting and reading the agent's analysis of a single ticker.

## Requirements

### Requirement: Single-ticker report
The system SHALL accept one ticker symbol and obtain its report by sending the A2A agent a
`ticker-analysis` request with that ticker only.

#### Scenario: Valid ticker
- **WHEN** a signed-in user calls `POST /api/reports/ticker` with `{"ticker": "aapl"}`
- **THEN** the response is 202 with a job, and the agent received `tickers: ["AAPL"]`

#### Scenario: Invalid ticker
- **WHEN** the ticker is empty, longer than 8 characters, or has characters other than letters and a single `.`
- **THEN** the response is 422 with code `VALIDATION_ERROR` and no A2A call is made

#### Scenario: Ticker not in universe
- **WHEN** the agent task ends `rejected`
- **THEN** the job reports `status: "rejected"` with a message that the ticker is not covered

#### Scenario: Completed
- **WHEN** the agent task is `completed`
- **THEN** `GET /api/jobs/{id}` returns the `ticker-report` markdown

#### Scenario: Concurrency limit
- **WHEN** a user already has an unfinished ticker job
- **THEN** a further `POST /api/reports/ticker` returns 429 with code `TOO_MANY_JOBS`

### Requirement: Ticker report page
The frontend SHALL let a signed-in user enter a ticker, validate it before sending, show progress, and render the returned markdown safely.

#### Scenario: Looking up a ticker
- **WHEN** a signed-in user submits a symbol on the ticker page
- **THEN** progress shows, then the report renders; an invalid symbol shows an inline error before any request is sent

### Requirement: Refusal reasons
A rejected job SHALL carry the app's message for the agent's reason code, and never the agent's text.

#### Scenario: Data being updated
- **WHEN** the agent rejects a task with reason `busy`
- **THEN** the job's message says the data is being updated

#### Scenario: No known code
- **WHEN** a rejected task has no code or an unknown one
- **THEN** the message says the ticker is not covered

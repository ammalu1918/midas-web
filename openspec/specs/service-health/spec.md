# service-health Specification

## Purpose

TBD - created by archiving change show-version. Update Purpose after archive.

## Requirements

### Requirement: Health endpoint reports version
`GET /api/health` SHALL be callable without a session and SHALL respond 200 with
`{"status": "ok", "version": <string>}`, where `version` is the installed midas-web package version, or
`"unknown"` when that version cannot be determined.

#### Scenario: Version available
- **WHEN** `GET /api/health` is called without a session and the package version is installed
- **THEN** the response is 200 `{"status": "ok", "version": "<installed package version>"}`

#### Scenario: Version unavailable
- **WHEN** `GET /api/health` is called and the package version cannot be determined
- **THEN** the response is 200 `{"status": "ok", "version": "unknown"}`

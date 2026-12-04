# report-settings Specification

## Purpose

Choosing how the weekly report is run, and limiting what those choices can cost.

## Requirements

### Requirement: Weekly report settings
The system SHALL accept a shortlist size from 1 to 20 (default 10) and an agent team flag (default off),
send them to the agent, and cache weekly reports per week and settings.

#### Scenario: Default
- **WHEN** a user requests the weekly report without settings
- **THEN** the agent receives `shortlist: 10` and `team: false`

#### Scenario: Different settings
- **WHEN** a report exists for the week and a user asks with different settings
- **THEN** a new job starts and the earlier report is kept

#### Scenario: After a restart
- **WHEN** a saved report exists for the week and settings and the backend has restarted
- **THEN** that report is returned and the agent is not called

#### Scenario: Out of range
- **WHEN** the shortlist is 0 or 21
- **THEN** the response is 422 and the agent is not called

### Requirement: Cost limit
A user SHALL have at most one unfinished weekly job that they started, and the page SHALL say before
starting that a team run costs more model tokens.

#### Scenario: Second run
- **WHEN** a user with an unfinished weekly job asks for different settings
- **THEN** the response is 429 with code `TOO_MANY_JOBS`

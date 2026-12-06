# long-term-value-mode Specification

## Purpose

TBD - created by archiving change long-term-value-mode. Update Purpose after archive.

## Requirements

### Requirement: Long-term value reports
The web app SHALL offer long-term value as a weekly strategy without an agent team, keep its reports
apart from other strategies, and show them with the not-validated warning.

#### Scenario: Request
- **WHEN** a user asks for the weekly long-term value report
- **THEN** the agent is asked for that mode without a team and without recording orders

### Requirement: Plans without a stop
The web app SHALL accept and show a plan that has no price stop.

#### Scenario: Buy
- **WHEN** a long-term value Buy is shown
- **THEN** its plan appears and no stop or target column is shown

### Requirement: Unsupported names
The web app SHALL list the names a report marks as unsupported.

#### Scenario: REITs
- **WHEN** a report lists unsupported tickers
- **THEN** they appear under "Not ranked: unsupported"

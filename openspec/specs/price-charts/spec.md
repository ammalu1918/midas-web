# price-charts Specification

## Purpose

TBD - created by archiving change chart-range. Update Purpose after archive.

## Requirements

### Requirement: Chosen timeline
Each price chart SHALL let the user choose 1, 3 or 6 months or 1, 2 or 5 years, SHALL start at one
year, and SHALL show the change over the timeline chosen.

#### Scenario: Shorter timeline
- **WHEN** the user chooses one month
- **THEN** only that month's closes are drawn, without a new request

#### Scenario: Longer history not available
- **WHEN** the longer history cannot be fetched
- **THEN** the chart already shown stays and the page says the longer history is not available

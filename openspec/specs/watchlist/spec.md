# watchlist Specification

## Purpose

Each user's own list of symbols and the latest saved report for each.

## Requirements

### Requirement: Personal watchlist
The system SHALL let each user add and remove symbols, validated like a ticker request, up to 20, visible
only to that user.

#### Scenario: Adding and removing
- **WHEN** a user adds `aapl` and later removes it
- **THEN** the list shows `AAPL` after adding and not after removing

#### Scenario: Limit
- **WHEN** a user with 20 symbols adds another
- **THEN** the response is 409 with code `WATCHLIST_FULL`

### Requirement: Latest report per symbol
The watchlist SHALL show the date of the user's latest saved report for each symbol and open it, and
SHALL NOT start any report without an explicit request.

#### Scenario: Opening the watchlist
- **WHEN** a user opens the watchlist
- **THEN** no request is sent to the agent

# track-record Specification

## Purpose

Showing how saved weekly buy picks performed against the market, and handling price data.

## Requirements

### Requirement: Performance of saved picks
The system SHALL show, for each week's first default-settings report, the weighted return of its buy
picks from their order price date to the latest close (cash earns zero), beside the return of SPY over
the same dates, using split-adjusted daily closes without dividends.

#### Scenario: Computing a week
- **WHEN** a saved weekly report has buy picks and closes are available
- **THEN** the pick return, SPY return and difference are shown with the dates used

#### Scenario: Missing price
- **WHEN** a close is missing for any pick
- **THEN** that week is marked incomplete and no total is shown for it

### Requirement: Price access
The backend SHALL cache closes, keep the Polygon key server-side, and disable the feature with a clear
message when no key is configured.

#### Scenario: No key
- **WHEN** `POLYGON_API_KEY` is unset
- **THEN** the page says track record is not configured and no price request is made

#### Scenario: Rate limited
- **WHEN** Polygon refuses a request for rate limiting
- **THEN** cached results are shown and the rest are marked pending

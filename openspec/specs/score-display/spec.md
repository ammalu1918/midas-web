# score-display Specification

## Purpose

TBD - created by archiving change repeatable-score. Update Purpose after archive.

## Requirements

### Requirement: Flags and runs are shown
The app SHALL badge a name Unstable or Near threshold when the record says so, and the stock page SHALL list the runs' scores and their spread.

#### Scenario: Unstable name
- **WHEN** a name is marked unstable
- **THEN** its row shows an "Unstable" badge

#### Scenario: Older record
- **WHEN** a record has no runs
- **THEN** nothing about runs is shown and the record is still accepted

### Requirement: News reason
When a name used no news and the record gives a reason, the badge SHALL read "News not used" followed by the reason: disabled for this method, no items, or the news fetch failed. An unknown reason SHALL make the record unusable.

#### Scenario: Failed fetch
- **WHEN** the reason is `fetch_failure`
- **THEN** the badge reads "News not used: the news fetch failed"

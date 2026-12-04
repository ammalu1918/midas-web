# decision-view Specification

## Purpose

Saved results shown for decisions: names ranked by score, changes since last week, data gaps,
unconfirmed headlines and a page per stock.

## Requirements

### Requirement: Ranked results
For a report with a structured record, the system SHALL list every name ranked by score with its action
and reason, and mark skipped names.

#### Scenario: Ranked
- **WHEN** a weekly report with a record is opened
- **THEN** names appear highest score first and skipped names last with their reason

#### Scenario: Older report
- **WHEN** a report has no record
- **THEN** its text is shown and the page says ranked results are not available

#### Scenario: Unusable record
- **WHEN** the agent returns a malformed record
- **THEN** the report is saved and shown without it

### Requirement: Data gaps are visible
Each name SHALL show its news status when news was absent, not used or unknown.

#### Scenario: Missing news
- **WHEN** a name's news status is `none`
- **THEN** the list shows "No news found" beside it

### Requirement: Changes since last week
The system SHALL show new and dropped names, action changes and score moves against the previous week's
report with the same settings.

#### Scenario: What changed
- **WHEN** a name moved from Hold to Buy
- **THEN** the change is listed with both scores

#### Scenario: No earlier week
- **WHEN** there is no earlier report with the same settings
- **THEN** the page says there is nothing to compare with

### Requirement: Stock page
The system SHALL show for one symbol its results across saved reports the user may see, with the latest
cases and cited figures, without contacting the agent.

#### Scenario: Stock history
- **WHEN** a user opens a symbol that appears in several reports
- **THEN** its actions and scores are listed newest first

#### Scenario: Another user's ticker report
- **WHEN** only another user's ticker report covers the symbol
- **THEN** none of its content is shown

### Requirement: Unconfirmed news
When a record lists unconfirmed headlines, the system SHALL show them as unconfirmed and not used.

#### Scenario: Unconfirmed news
- **WHEN** a name has an unconfirmed headline
- **THEN** it is shown with publisher, link and that label

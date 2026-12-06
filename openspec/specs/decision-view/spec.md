# decision-view Specification

## Purpose

Saved results shown for decisions: names ranked by score, changes since last week, data gaps,
unconfirmed headlines and a page per stock.

## Requirements

### Requirement: Ranked results
For a report with a structured record, the system SHALL list every name grouped by call into Buy, Hold,
Sell and No call, highest score first and then by screen rank, with its reason, and mark skipped names.

#### Scenario: Ranked
- **WHEN** a weekly report with a record is opened
- **THEN** Buys come first, highest score first, and skipped names appear under No call with their reason

#### Scenario: Week without a Buy
- **WHEN** a weekly report has no Buy
- **THEN** the page says "No Buy candidates this week." and lists up to five Holds under Closest Holds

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
cases, without contacting the agent.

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

### Requirement: Choosing a strategy
The weekly page SHALL offer Balanced, the default, and Momentum, and SHALL show strategies the agent
does not have as unavailable.

#### Scenario: Momentum
- **WHEN** a user asks for the momentum report
- **THEN** a momentum run is requested without an agent team and without recording paper orders

### Requirement: Modes stay apart
Saved weekly reports SHALL be reused and compared only within the same mode, and the track record SHALL
use balanced reports only.

#### Scenario: Both in one week
- **WHEN** balanced and momentum reports are asked for in the same week
- **THEN** each is run and saved separately

### Requirement: Momentum is marked and planned
A momentum result SHALL say it is not validated and SHALL show each Buy's plan, labelled as not a
forecast.

#### Scenario: Momentum Buy
- **WHEN** a momentum report with a Buy is opened
- **THEN** the warning and the Buy's dates and exit conditions are shown

### Requirement: Screen facts and evidence
The system SHALL show each name's screen rank and sector when the record has them, and badge a name the
agent flagged as low evidence.

#### Scenario: Low evidence
- **WHEN** a name is flagged as low evidence
- **THEN** a badge says why

#### Scenario: Names passed over
- **WHEN** the record lists names the sector cap passed over
- **THEN** they are listed with sector and screen rank

### Requirement: Citations are not shown
The system SHALL NOT show citation lists or cited figures with a report.

#### Scenario: Report with citations
- **WHEN** a saved report whose text lists citations is opened, copied or downloaded
- **THEN** the lists are left out and the stored report is unchanged

### Requirement: Price and one-year chart
When price lookup is configured, the system SHALL show for each name in a report its latest daily
close, with that close's date, and a chart of the past year's closes.

#### Scenario: Report opened
- **WHEN** a report with ranked results is opened
- **THEN** every name has its latest close and a one-year chart

#### Scenario: Price unavailable
- **WHEN** a name's prices cannot be fetched and none are cached
- **THEN** the page says so and the rest of the report is shown

#### Scenario: Not configured
- **WHEN** no price key is configured
- **THEN** no price cards are shown

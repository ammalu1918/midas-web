## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: Screen facts and evidence
The system SHALL show each name's screen rank and sector when the record has them, and badge a name the
agent flagged as low evidence.

#### Scenario: Low evidence
- **WHEN** a name is flagged as low evidence
- **THEN** a badge says why

#### Scenario: Names passed over
- **WHEN** the record lists names the sector cap passed over
- **THEN** they are listed with sector and screen rank

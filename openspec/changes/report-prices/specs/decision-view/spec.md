## MODIFIED Requirements

### Requirement: Stock page
The system SHALL show for one symbol its results across saved reports the user may see, with the latest
cases, without contacting the agent.

#### Scenario: Stock history
- **WHEN** a user opens a symbol that appears in several reports
- **THEN** its actions and scores are listed newest first

#### Scenario: Another user's ticker report
- **WHEN** only another user's ticker report covers the symbol
- **THEN** none of its content is shown

## ADDED Requirements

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

# token-costs Specification

## Purpose

TBD - created by archiving change token-usage. Update Purpose after archive.

## Requirements

### Requirement: Token cost page
The web app SHALL show calls, tokens and estimated cost in total, by report type and by report, for
the reports the user may see, and SHALL never show who owns a report.

#### Scenario: Another user's ticker report
- **WHEN** another user has a ticker report with a token count
- **THEN** it is not listed or totalled

### Requirement: Honest gaps
The page SHALL mark reports without a count as not recorded, and SHALL say the totals are incomplete
while any are shown. A rule-based report without a count SHALL be shown as using no model.

#### Scenario: Older report
- **WHEN** a balanced report was saved before tokens were counted
- **THEN** it shows "Not recorded" and the totals are marked incomplete

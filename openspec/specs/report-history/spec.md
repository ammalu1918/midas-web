# report-history Specification

## Purpose

Keeping completed reports, controlling who sees them, and browsing and comparing them.

## Requirements

### Requirement: Saved reports
The system SHALL save every completed report, including when no browser is polling, and keep it across
restarts.

#### Scenario: Restart
- **WHEN** a report completed and the backend restarts
- **THEN** the report is still listed and can be opened

#### Scenario: User leaves while it runs
- **WHEN** a job completes after the user has closed the page
- **THEN** the report appears in history

### Requirement: Report visibility
Weekly reports SHALL be visible to every allow-listed user; ticker reports only to the user who asked.

#### Scenario: Another user's ticker report
- **WHEN** a user requests another user's ticker report by id
- **THEN** the response is 404

### Requirement: Browsing and comparing
The frontend SHALL list saved reports newest first, open one, and show two weekly reports side by side
with the picks that were added and dropped.

#### Scenario: Comparing weeks
- **WHEN** a user selects two weekly reports
- **THEN** both render and added and dropped symbols are listed

### Requirement: Deleting
A user SHALL be able to delete their own ticker reports and no others.

#### Scenario: Deleting a weekly report
- **WHEN** a user tries to delete a weekly report
- **THEN** the response is 403 and the report remains

### Requirement: Riding out failed status checks
A failed status check SHALL NOT fail a running job; the job fails only when checks keep failing for
five minutes.

#### Scenario: One failed check
- **WHEN** a status check fails once while a job is running
- **THEN** the job stays open, still counts toward the user's limit, and is saved when it completes

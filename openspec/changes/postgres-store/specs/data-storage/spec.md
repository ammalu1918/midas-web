## ADDED Requirements

### Requirement: PostgreSQL storage
The system SHALL keep saved reports, watchlists and cached prices in PostgreSQL.

#### Scenario: Survives restart
- **WHEN** the app restarts after saving a report
- **THEN** the report is still listed

#### Scenario: Database unreachable at startup
- **WHEN** the configured database cannot be reached
- **THEN** startup fails with a message that contains no password

#### Scenario: Newer schema
- **WHEN** the database schema is newer than the code supports
- **THEN** startup fails and the database is unchanged

#### Scenario: Watchlist limit under concurrency
- **WHEN** two requests add symbols to a watchlist with one place left
- **THEN** only one symbol is added

### Requirement: One-time import
The system SHALL provide a command that copies an existing SQLite database into PostgreSQL.

#### Scenario: Data copied
- **WHEN** the import runs into an empty database
- **THEN** every report, watchlist row and price series is present and unchanged, and the SQLite file
  is not modified

#### Scenario: Target not empty
- **WHEN** the target already holds data
- **THEN** nothing is copied and the reason is shown

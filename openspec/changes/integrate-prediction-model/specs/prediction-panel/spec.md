## ADDED Requirements

### Requirement: Point-in-time features
Each feature value for a date SHALL be computed only from data with available_at on or before that date, and SHALL be
unchanged by the addition of rows dated after it.

#### Scenario: Later rows ignored
- **WHEN** rows dated after a feature date are added to the store
- **THEN** the feature values for that date are identical

### Requirement: Defined features
The panel SHALL provide mom_12_1, mom_3, vol_60, value and quality as defined in the design, using prices adjusted only
for splits with ex-date on or before the feature date, and facts as known at that date.

#### Scenario: Future split
- **WHEN** a split has an ex-date after the feature date
- **THEN** the price-based features equal those computed without it

### Requirement: Labels
The panel SHALL label each row with forward excess return over the horizon using next-bar entry and delisting exits,
and SHALL leave labels empty until the horizon has completed.

#### Scenario: Incomplete horizon
- **WHEN** the horizon has not elapsed for a date
- **THEN** its label is empty and it is not used for training

### Requirement: Universe per date
The panel SHALL include the members of each date from membership history, including names later delisted.

#### Scenario: Delisted name
- **WHEN** a company was delisted after a date
- **THEN** it appears in that date's panel with its delisting return in the label

### Requirement: Missing data handling
Missing inputs SHALL be recorded, and names with more than the configured number of missing inputs SHALL abstain.

#### Scenario: No TTM
- **WHEN** a name has fewer than four known quarters
- **THEN** value and quality are missing and the missing-input count is recorded

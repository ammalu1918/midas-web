## ADDED Requirements

### Requirement: Append-only outlook records
Each outlook SHALL be stored append-only with its inputs, method version and scenario text.

#### Scenario: No edits
- **WHEN** an outlook has been stored
- **THEN** later runs add new records and do not modify it

### Requirement: Monthly scoring
After each month the system SHALL record the realized return and whether it fell inside the stated bands, and SHALL
report the share inside the stated bands overall and by name.

#### Scenario: Band hit rate
- **WHEN** the month ends
- **THEN** the share of outcomes inside the 68 percent and 90 percent bands is reported

### Requirement: Probability gating
The system SHALL NOT display probability statements unless calibration over at least the configured minimum sample is
within the configured tolerance.

#### Scenario: Insufficient history
- **WHEN** fewer outcomes than the minimum exist
- **THEN** no probability statement is shown

### Requirement: Scorecard integration
Calibration results SHALL appear on the scorecard, including periods where the ranges performed poorly.

#### Scenario: Poor calibration visible
- **WHEN** realized outcomes fall outside the stated bands more often than expected
- **THEN** the scorecard shows it

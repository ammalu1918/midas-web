## ADDED Requirements

### Requirement: Model estimate on the card
Each card SHALL show expected excess return, the interval and the abstain state, labelled "model estimate, not a forecast".

#### Scenario: Abstain
- **WHEN** a name abstains
- **THEN** the card states that no estimate is given and why

### Requirement: Probability gating
Probabilities SHALL be shown only when calibration over the configured minimum sample is within tolerance.

#### Scenario: Not yet calibrated
- **WHEN** the sample is below the minimum
- **THEN** no probability is shown

### Requirement: Scoring after the horizon
After each horizon the system SHALL compute IC, decile returns and interval coverage, and SHALL show them on the scorecard
with sample sizes and the held-out verdict.

#### Scenario: Poor performance visible
- **WHEN** realized IC is near zero or negative
- **THEN** the scorecard shows it and the prediction display carries a not-validated flag

### Requirement: Not-validated flag
Prediction fields SHALL carry a not-validated flag until a passing held-out verdict exists for the base model.

#### Scenario: No verdict
- **WHEN** no passing verdict exists
- **THEN** prediction fields show the flag

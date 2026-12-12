## ADDED Requirements

### Requirement: Predict step in the weekly run
The weekly run SHALL execute a predict step after the thesis step and SHALL store its output append-only with the model
version, config hash and agent weight.

#### Scenario: Stored prediction
- **WHEN** the weekly run completes
- **THEN** each scored name has a stored prediction row with versions and weights

### Requirement: Walk-forward training only
Predictions for a date SHALL use only labels that were fully known on that date.

#### Scenario: Recent labels excluded
- **WHEN** a date's horizon has not elapsed
- **THEN** its label is not used to train or calibrate predictions made earlier or on that date

### Requirement: Bounded agent influence
The agent score SHALL be used only through a learned weight that is zero until forward-recorded agent history shows a
significant out-of-sample improvement, and backfilled agent scores SHALL NOT be used to estimate it.

#### Scenario: No qualifying history
- **WHEN** insufficient forward-recorded agent history exists
- **THEN** the agent weight is zero and final equals base

### Requirement: Independence from labels and risk
Prediction output SHALL NOT change Buy, Hold or Sell labels, stops, targets, position limits or the kill switch.

#### Scenario: Large expected return
- **WHEN** a prediction shows a high expected return for a Sell-labelled name
- **THEN** the label and plan are unchanged

### Requirement: Failure isolation
A failure in the predict step SHALL NOT alter the thesis, label or plan outputs, and SHALL raise a data-gap alert.

#### Scenario: Model error
- **WHEN** the predict step raises an error
- **THEN** the report is produced without prediction fields and an alert is created

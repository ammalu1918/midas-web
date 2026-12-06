## ADDED Requirements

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

## ADDED Requirements

### Requirement: Evidence-based scenarios
The scenario agent SHALL produce bull, base and bear scenarios using only provided evidence, each with its driver, the
dated catalysts inside the month, and what would invalidate it.

#### Scenario: Cited scenarios
- **WHEN** a scenario is produced
- **THEN** each claim cites at least one resolvable evidence id

### Requirement: No agent-generated numbers
The agent SHALL NOT introduce numeric values, and any number in its text SHALL match a provided input.

#### Scenario: Unmatched number
- **WHEN** a number in the text does not match any input
- **THEN** verification fails and the scenario is not published

### Requirement: Catalysts as known at as_of
Catalyst dates SHALL come from stored events with available_at on or before as_of.

#### Scenario: Late-announced event
- **WHEN** an event was announced after as_of
- **THEN** it is not used

### Requirement: Repeatability
Scenario generation SHALL be repeated and the name flagged unstable when the repeats disagree in direction ordering or
key drivers beyond the configured tolerance.

#### Scenario: Disagreeing runs
- **WHEN** repeated runs rank the scenarios differently
- **THEN** the name is flagged unstable

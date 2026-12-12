## ADDED Requirements

### Requirement: Range bar and scenarios on the card
Each name card SHALL show the one-month range, the base rates with sample sizes, and the bull, base and bear scenarios.

#### Scenario: Card content
- **WHEN** a card is rendered
- **THEN** it shows the range, base rates, scenarios and catalysts

### Requirement: Labelling
The outlook SHALL be labelled "outlook, not a forecast" and SHALL NOT present a single predicted price or a price target.

#### Scenario: Forbidden wording
- **WHEN** generated text contains "predicted price", "price target", "will rise" or "guaranteed"
- **THEN** the build fails

### Requirement: Flags
The outlook SHALL show flags for low evidence, unstable, fat tails and not validated where they apply.

#### Scenario: Unvalidated mode
- **WHEN** the name comes from a mode without a passing verdict
- **THEN** the outlook shows the not-validated flag

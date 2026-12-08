## ADDED Requirements

### Requirement: Replay of momentum picks
The app SHALL show a paper portfolio that follows the saved momentum top 10 reports under the
buying, selling and cost rules in the design, using only closes up to the day of each decision.

#### Scenario: Stop reached
- **WHEN** a holding closes at or below its trailing stop
- **THEN** it is sold at the next close and the cash is free for a later week's Buys

#### Scenario: Missing price
- **WHEN** a price needed for the calculation cannot be had
- **THEN** the page says the portfolio is incomplete and shows no total

### Requirement: Comparison with SPY
The page SHALL show the portfolio's value, SPY's value for the same money and dates, and each one's
worst fall from a peak, and SHALL say that no real money or orders are involved.

#### Scenario: Shown
- **WHEN** a signed-in person opens the Paper portfolio page
- **THEN** holdings, trades and both values are shown

### Requirement: Weekly report without a person
A weekly job SHALL refresh the agent's data and save the momentum top 10, and SHALL record clearly
when it fails.

#### Scenario: Agent not running
- **WHEN** the job cannot reach the agent
- **THEN** it ends with an error in its log and saves nothing

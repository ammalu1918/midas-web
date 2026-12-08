## ADDED Requirements

### Requirement: Own entries
A signed-in person SHALL be able to add, edit and delete their own deposits, withdrawals, buys and
sells, and SHALL NOT see or change anyone else's.

#### Scenario: Overspending
- **WHEN** a change would make cash or shares held negative at any date
- **THEN** it is refused with the reason and nothing changes

### Requirement: Estimated tax
The page SHALL show realized gains by calendar year, split into short and long term with the oldest
shares sold first, and the tax at rates the person enters, and SHALL say it is not tax advice.

#### Scenario: Loss offsets gain
- **WHEN** a year has a short-term loss and a larger long-term gain
- **THEN** only the difference is taxed, at the long-term rate

### Requirement: Splits
Shares held through a stock split SHALL be adjusted, with the total cost unchanged.

#### Scenario: Two for one
- **WHEN** a held stock splits two for one
- **THEN** the quantity doubles and the cost per share halves

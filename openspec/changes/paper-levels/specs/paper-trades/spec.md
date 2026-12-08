## ADDED Requirements

### Requirement: Stop loss and target
A person SHALL be able to set, change and remove a stop loss and a target on a stock they hold. The
app SHALL sell all shares of it at the first final close after the level was set that is at or below
the stop or at or above the target, record the sale with its reason, and remove the levels.

#### Scenario: Stop reached while away
- **WHEN** a close reached the stop days before the page is opened
- **THEN** one sale is recorded, dated and priced at that close

#### Scenario: Sold by hand
- **WHEN** the person records their own sale of the stock
- **THEN** its levels are removed

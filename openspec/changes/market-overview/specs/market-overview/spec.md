## ADDED Requirements

### Requirement: Index bar
The app SHALL show, on every signed-in page, the day's change (in dollars and percent, green for a rise and red
for a fall) and price of SPY, DIA and ONEQ labelled S&P 500, Dow and Nasdaq Composite, SHALL say that these are ETFs, and SHALL show the
time of the data.

#### Scenario: Bar shown
- **WHEN** a signed-in person opens any page and market data is available
- **THEN** the three entries are shown at the top

### Requirement: Official close
After 4 PM Eastern the prices and changes shown SHALL be the session's official closes, ignoring
after-hours trades, and SHALL be labelled as closing prices.

#### Scenario: Evening
- **WHEN** a stock trades after hours at a different price from its close
- **THEN** the close is shown

### Requirement: Daily movers
The Market page SHALL list up to 10 gainers and 10 losers among US common stocks priced at $5 or
more with $20M or more traded that day, leaving out stocks that split that day.

#### Scenario: Filtered out
- **WHEN** a fund, a penny stock or a thinly traded stock moves the most
- **THEN** it is not listed

### Requirement: Refresh
The app SHALL ask for new data every 15 minutes while open. The server SHALL cache results so that
more users do not mean more Polygon requests, and SHALL keep the last values, marked as old, when a
refresh fails.

#### Scenario: Refresh fails
- **WHEN** Polygon cannot be reached
- **THEN** the last values are shown and marked as not refreshed

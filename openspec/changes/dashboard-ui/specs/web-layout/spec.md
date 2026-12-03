## ADDED Requirements

### Requirement: Dashboard layout
The frontend SHALL show every signed-in page with side navigation to the weekly and ticker pages, the
signed-in email and a sign-out control.

#### Scenario: Signed-in page
- **WHEN** a signed-in user opens the weekly page
- **THEN** navigation links to both report pages, the email and a sign-out button are shown

### Requirement: Ticker search
The frontend SHALL offer a ticker search on every signed-in page that opens the ticker page with the
searched text filled in, without starting a report.

#### Scenario: Searching a symbol
- **WHEN** a signed-in user submits a symbol in the search
- **THEN** the ticker page shows it in the symbol box and no report request is sent

#### Scenario: Empty search
- **WHEN** the user submits a blank search
- **THEN** the current page stays unchanged

#### Scenario: Searching the same symbol again
- **WHEN** the user has edited the symbol box and searches the previous symbol again
- **THEN** the box shows the searched symbol

#### Scenario: Searching while a report runs
- **WHEN** a ticker report is in progress and the user searches another symbol
- **THEN** the box shows the new symbol and the running report keeps showing progress

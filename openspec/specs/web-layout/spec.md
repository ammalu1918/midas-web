# web-layout Specification

## Purpose

The shared layout of the web interface and the tools for reading and handling a report.

## Requirements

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

### Requirement: Report tools
The frontend SHALL render markdown tables in a report and let the user copy, download and print it and
jump to its sections.

#### Scenario: Report with tables and sections
- **WHEN** a completed report contains a markdown table and several sections
- **THEN** the table renders as a table and each section has a jump button

#### Scenario: Copying and printing
- **WHEN** the user chooses copy or print
- **THEN** the report markdown is placed on the clipboard, or the print dialog opens

### Requirement: Display preferences
The frontend SHALL let the user choose a theme and collapse the menu, and remember both in the browser.

#### Scenario: Choosing a theme
- **WHEN** the user selects the dark theme
- **THEN** the page uses it and the choice is remembered

#### Scenario: Collapsing the menu
- **WHEN** the user collapses the menu
- **THEN** the navigation links keep their names

### Requirement: Recent symbols
The frontend SHALL keep up to six recently requested symbols per signed-in email in the browser.

#### Scenario: Reusing a recent symbol
- **WHEN** the user chooses a recent symbol
- **THEN** the symbol box is filled and no report request is sent

#### Scenario: Separate users and clearing
- **WHEN** another user signs in on the same browser, or the user clears the list
- **THEN** the earlier symbols are not shown

### Requirement: Sidebar version
The frontend SHALL show the app version as `v<version>` in small muted text at the bottom of the sidebar,
using the version from `/api/health` fetched once when the sidebar mounts. It SHALL show nothing in that
place when the request fails or the sidebar is collapsed.

#### Scenario: Version shown
- **WHEN** a signed-in user opens any page and `/api/health` returns version `1.2.3`
- **THEN** the bottom of the sidebar shows `v1.2.3`

#### Scenario: Health request fails
- **WHEN** a signed-in user opens a page and the `/api/health` request fails
- **THEN** no version text is shown and the rest of the page works normally

#### Scenario: Collapsed sidebar
- **WHEN** the user collapses the sidebar
- **THEN** the version text is not shown, and it is shown again when the sidebar is expanded

#### Scenario: Fetched once
- **WHEN** the user navigates between pages within the signed-in layout
- **THEN** `/api/health` is not requested again

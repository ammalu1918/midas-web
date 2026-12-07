## ADDED Requirements

### Requirement: Admin menu
Administrators SHALL see an Admin menu in the navigation: clicking Admin opens the Users page and shows links to the Users page (`/admin/users`:
add a person and the Allow list) and the Audit page (`/admin/audit`: the Access audit). The two pages SHALL
link to each other. Non-administrators SHALL see no menu and SHALL be redirected from both pages.

#### Scenario: Menu
- **WHEN** an Administrator clicks Admin
- **THEN** the Users page is shown, with Users and Audit links under Admin

#### Scenario: Old address
- **WHEN** an Administrator opens `/admin`
- **THEN** the Users page is shown

#### Scenario: Collapsed sidebar
- **WHEN** the sidebar is collapsed
- **THEN** the Admin icon links to the Users page

#### Scenario: Non-administrator redirected
- **WHEN** a non-administrator opens `/admin/users` or `/admin/audit`
- **THEN** they are redirected and no admin data is requested

## MODIFIED Requirements

### Requirement: Admin page access
The app SHALL provide **Admin pages** under `/admin`, and a navigation menu for them, only for
Administrators. A signed-in person who is not an Administrator SHALL be redirected from `/admin` to `/`
and SHALL NOT see the link. The link and the page follow `is_admin` from `GET /api/me`.

#### Scenario: Administrator sees link and page
- **WHEN** a signed-in Administrator opens the app and then `/admin`
- **THEN** the navigation shows an Admin menu, `/admin` shows the Users page and the Audit page shows the Access audit

#### Scenario: Non-administrator has no link
- **WHEN** a signed-in non-administrator opens the app
- **THEN** the navigation has no Admin menu

#### Scenario: Non-administrator redirected
- **WHEN** a signed-in non-administrator opens `/admin`
- **THEN** they are redirected to `/`, no Allow list or audit data is shown, and they stay signed in

#### Scenario: Signed out
- **WHEN** a person who is not signed in opens `/admin`
- **THEN** they see the same sign-in screen as for any other page

### Requirement: Show the Access audit
`GET /api/admin/audit` SHALL return the 50 most recent **Access audit** entries, newest first, and the
**Audit page** SHALL show them read-only, with no edit, delete, export, search or paging controls.

#### Scenario: Last 50
- **WHEN** 60 entries exist and an Administrator calls `GET /api/admin/audit`
- **THEN** the response is 200 with the 50 newest entries, newest first, each with actor, action, target and time

#### Scenario: Empty
- **WHEN** no entries exist
- **THEN** the response is 200 with an empty list and the page shows an empty state

#### Scenario: Read-only
- **WHEN** any of `POST`, `PUT`, `PATCH` or `DELETE` is called on `/api/admin/audit`
- **THEN** the response is 405 and nothing changes

#### Scenario: Refreshes after a change
- **WHEN** an Administrator completes an action on the Users page and opens the Audit page
- **THEN** the shown audit includes that action's entry without reloading the app

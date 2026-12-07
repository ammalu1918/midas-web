# admin-page Specification

## Purpose

TBD - created by archiving change admin-page. Update Purpose after archive.

## Requirements

### Requirement: Admin page access
The app SHALL provide an **Admin page** at `/admin`, and a navigation link to it, only for
Administrators. A signed-in person who is not an Administrator SHALL be redirected from `/admin` to `/`
and SHALL NOT see the link. The link and the page follow `is_admin` from `GET /api/me`.

#### Scenario: Administrator sees link and page
- **WHEN** a signed-in Administrator opens the app and then `/admin`
- **THEN** the navigation shows an Admin link and the Admin page renders the Allow list and the Access audit

#### Scenario: Non-administrator has no link
- **WHEN** a signed-in non-administrator opens the app
- **THEN** the navigation has no Admin link

#### Scenario: Non-administrator redirected
- **WHEN** a signed-in non-administrator opens `/admin`
- **THEN** they are redirected to `/`, no Allow list or audit data is shown, and they stay signed in

#### Scenario: Signed out
- **WHEN** a person who is not signed in opens `/admin`
- **THEN** they see the same sign-in screen as for any other page

### Requirement: List the Allow list
`GET /api/admin/users` SHALL return every **Allowed user** with their email and whether they are an
Administrator, and the Admin page SHALL show them.

#### Scenario: Listing
- **WHEN** an Administrator calls `GET /api/admin/users` and the list has `a@x.com` (Administrator) and `b@x.com`
- **THEN** the response is 200 with both entries, `a@x.com` having `is_admin` true and `b@x.com` false

### Requirement: Add an Allowed user
An Administrator SHALL be able to add a person to the **Allow list** by email, optionally as an
Administrator, with `POST /api/admin/users` and from the Admin page. The email SHALL be normalised
(trimmed, lower-cased) and validated with the same rules the command line uses. The new person can sign
in on their next attempt without a restart.

#### Scenario: Add
- **WHEN** an Administrator calls `POST /api/admin/users` with `{"email": "  New@X.com "}`
- **THEN** the response is 201, `new@x.com` is on the Allow list as a non-administrator, and that person can sign in

#### Scenario: Add as Administrator
- **WHEN** an Administrator calls `POST /api/admin/users` with `{"email": "new@x.com", "is_admin": true}`
- **THEN** the response is 201, `new@x.com` is an Administrator, and their next `GET /api/me` shows `is_admin` true

#### Scenario: Already on the list
- **WHEN** an Administrator adds an address that is already on the Allow list, in any letter case
- **THEN** the response is 409 with code `ALREADY_ON_LIST` and message "already on the list", and the existing entry (including its Administrator status) is unchanged

#### Scenario: Invalid email
- **WHEN** an Administrator calls `POST /api/admin/users` with `{"email": "not-an-email"}` or an empty email
- **THEN** the response is 422 with code `VALIDATION_ERROR`, the Allow list is unchanged, and no audit entry is written

#### Scenario: Page shows the errors
- **WHEN** an Administrator submits an existing or invalid address in the Admin page form
- **THEN** the page shows "already on the list" or an invalid-email message respectively and the list is unchanged

### Requirement: Removal
An Administrator SHALL be able to perform a **Removal** with `DELETE /api/admin/users/{email}` and from the
Admin page. Removal SHALL end the person's access on their next request and SHALL keep their saved reports
and watchlist, which return if the address is added again. The page SHALL ask for confirmation
(`window.confirm`) before sending the request, and SHALL send nothing if the Administrator cancels.

#### Scenario: Removal ends access
- **WHEN** an Administrator removes `b@x.com` while `b@x.com` is signed in
- **THEN** the response is 200 and `b@x.com`'s next API request returns 401

#### Scenario: Data kept and restored
- **WHEN** `b@x.com` had reports and a watchlist, is removed, and is later added again
- **THEN** their reports and watchlist are unchanged by the removal and are visible to them again after re-adding

#### Scenario: Removing an unknown address
- **WHEN** an Administrator removes an address that is not on the Allow list
- **THEN** the response is 404 with code `NOT_FOUND` and no audit entry is written

#### Scenario: Confirm before removing
- **WHEN** an Administrator clicks Remove on the Admin page
- **THEN** a confirmation dialog appears; on cancel no request is sent, on confirm `DELETE /api/admin/users/{email}` is sent and the list refreshes

### Requirement: Grant and revoke Administrator
An Administrator SHALL be able to grant or revoke the **Administrator** role of an Allowed user with
`PUT /api/admin/users/{email}/admin` (body `{"is_admin": true|false}`) and from the Admin page. The page
SHALL ask for confirmation before revoking. The change takes effect on that person's next request.

#### Scenario: Grant
- **WHEN** an Administrator calls `PUT /api/admin/users/b@x.com/admin` with `{"is_admin": true}`
- **THEN** the response is 200 and `b@x.com`'s next `GET /api/me` shows `is_admin` true

#### Scenario: Revoke
- **WHEN** two Administrators exist and one calls `PUT /api/admin/users/b@x.com/admin` with `{"is_admin": false}` for the other
- **THEN** the response is 200 and `b@x.com`'s next `GET /api/admin/users` returns 403

#### Scenario: Confirm before revoking
- **WHEN** an Administrator clicks Revoke admin on the Admin page
- **THEN** a confirmation dialog appears; on cancel no request is sent, on confirm the request is sent and the list refreshes

#### Scenario: No confirmation to grant
- **WHEN** an Administrator clicks Grant admin on the Admin page
- **THEN** the request is sent without a confirmation dialog

#### Scenario: Unchanged value
- **WHEN** an Administrator sets `is_admin` to the value the person already has
- **THEN** the response is 200, nothing changes, and no audit entry is written

### Requirement: Page protects the acting Administrator
The Admin page API SHALL refuse an Administrator's removal of themselves and revocation of their own
Administrator role, whether or not other Administrators exist, and the page SHALL not offer those actions
on the Administrator's own row.

#### Scenario: Self-removal refused
- **WHEN** an Administrator calls `DELETE /api/admin/users/{their own email}` while another Administrator exists
- **THEN** the response is 409 with code `SELF_CHANGE` and they remain on the Allow list

#### Scenario: Self-demotion refused
- **WHEN** an Administrator calls `PUT /api/admin/users/{their own email}/admin` with `{"is_admin": false}` while another Administrator exists
- **THEN** the response is 409 with code `SELF_CHANGE` and they remain an Administrator

#### Scenario: Own row has no destructive actions
- **WHEN** the Admin page shows the signed-in Administrator's own row
- **THEN** it has no Remove or Revoke admin button

#### Scenario: Self-guard compares emails without regard to case
- **WHEN** an Administrator calls `DELETE /api/admin/users/{their own email in different letter case}`
- **THEN** the response is 409 with code `SELF_CHANGE`

### Requirement: Last Administrator guard
The system SHALL refuse any change to the **Allow list** that would take the number of Administrators from
one to zero (a Removal of the last Administrator, or revoking their role) with 409 and code
`LAST_ADMIN`, and SHALL allow a change from zero Administrators to the first. The guard, the change and the
**Access audit** entry SHALL happen in one atomic step, shared by the Admin page and the command line, and
SHALL hold when requests arrive concurrently.

#### Scenario: Removing the last Administrator refused
- **WHEN** exactly one Administrator exists and a change would remove them or revoke their role (from the command line, or from the page's API by a request that passes the self-change rule)
- **THEN** it is refused with `LAST_ADMIN` (HTTP 409 on the API), the Allow list and roles are unchanged, and no audit entry is written

#### Scenario: Sole Administrator removes themselves on the page
- **WHEN** the only Administrator calls `DELETE /api/admin/users/{their own email}`
- **THEN** the response is 409 with code `SELF_CHANGE` (the self-change rule is checked first) and nothing changes

#### Scenario: First Administrator allowed
- **WHEN** no Administrator exists and `grant-admin` is run for an Allowed user (or `add --admin` for a new person)
- **THEN** the change succeeds and exactly one Administrator exists

#### Scenario: Two to one allowed
- **WHEN** two Administrators exist and one is removed or revoked
- **THEN** the change succeeds and one Administrator remains

#### Scenario: Concurrent last-administrator race
- **WHEN** exactly two Administrators exist and two requests, each taking a different one of them off the Administrators (removal or revoke), are processed at the same time
- **THEN** exactly one succeeds and the other is refused with `LAST_ADMIN`, so at least one Administrator always remains

#### Scenario: Refusal is reported on the page
- **WHEN** the Admin page receives a 409 `LAST_ADMIN` or `SELF_CHANGE`
- **THEN** it shows the error message, keeps the list as it was, and the person stays signed in

### Requirement: Command line manages Administrators
The existing allow-list management command SHALL support `add --admin <email>`, `grant-admin <email>` and
`revoke-admin <email>`, and every command-line change SHALL go through the same email rules, guard and audit
as the Admin page. It SHALL exit non-zero with a message when a change is refused. The command line is the
way to create the first Administrator and the recovery path.

#### Scenario: Add an Administrator
- **WHEN** `add --admin new@x.com` is run
- **THEN** `new@x.com` is on the Allow list as an Administrator and the audit has an `add` entry with actor `cli`

#### Scenario: Grant and revoke
- **WHEN** `grant-admin b@x.com` and later `revoke-admin b@x.com` are run, with another Administrator present
- **THEN** each succeeds and the audit has a `grant_admin` and a `revoke_admin` entry for `b@x.com` with actor `cli`

#### Scenario: Guard applies to the command line
- **WHEN** `revoke-admin` or `remove` is run for the only Administrator
- **THEN** it exits non-zero with a `LAST_ADMIN` message and changes nothing

#### Scenario: Self-change rule does not apply to the command line
- **WHEN** two Administrators exist and `remove` is run for either
- **THEN** it succeeds (the self-change rule applies only to the Admin page, since the command line has no signed-in person)

#### Scenario: Invalid and duplicate email
- **WHEN** `add` is run with an invalid email, or with an address already on the list
- **THEN** it exits non-zero with the same messages as the page ("already on the list" for a duplicate) and writes no audit entry

#### Scenario: Unknown address
- **WHEN** `remove`, `grant-admin` or `revoke-admin` is run for an address not on the Allow list
- **THEN** it exits non-zero with a not-found message and writes no audit entry

### Requirement: Access audit
The system SHALL record every change to the **Allow list** and to who is an **Administrator** in the
**Access audit**: the actor (the signed-in email, or `cli`), the action (`add`, `remove`, `grant_admin` or
`revoke_admin`), the target email and the time. The record SHALL be written in the same transaction as the
change, so a change and its entry exist together or not at all. Entries SHALL never be edited or deleted
by the app.

#### Scenario: Page change is audited
- **WHEN** Administrator `a@x.com` adds `b@x.com` from the Admin page
- **THEN** the audit has one new entry with actor `a@x.com`, action `add`, target `b@x.com` and a time

#### Scenario: Each action is recorded
- **WHEN** an Administrator removes one person, grants the role to another and revokes it from a third
- **THEN** the audit gains entries with actions `remove`, `grant_admin` and `revoke_admin` and the matching targets

#### Scenario: Refused changes leave no entry
- **WHEN** a change is refused (invalid email, duplicate, `LAST_ADMIN`, `SELF_CHANGE`, unknown address)
- **THEN** no audit entry is written

#### Scenario: Audit failure undoes the change
- **WHEN** writing the audit entry fails during a change
- **THEN** the change is not applied and the caller receives an error

#### Scenario: Insert-only
- **WHEN** the app runs against its database
- **THEN** there is no API or command that updates or deletes an audit entry, and a database-level update or delete of an audit row is rejected

#### Scenario: Audit outlives a Removal
- **WHEN** a person is removed
- **THEN** earlier audit entries naming them as actor or target are still present

### Requirement: Show the Access audit
`GET /api/admin/audit` SHALL return the 50 most recent **Access audit** entries, newest first, and the
**Admin page** SHALL show them read-only, with no edit, delete, export, search or paging controls.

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
- **WHEN** an Administrator completes an action on the Admin page
- **THEN** the shown audit includes that action's entry without a manual reload

### Requirement: Migration and rollout
The schema migration SHALL add the Administrator role (off for every existing entry) and the Access audit
table, SHALL NOT remove or change any existing entry or its sign-in, and SHALL NOT create an Administrator.
The deploy runbook SHALL state that there are no Administrators until `grant-admin` or `add --admin` is run.

#### Scenario: Existing users keep access, nobody is admin
- **WHEN** the migration runs on a database with three Allowed users
- **THEN** all three can still sign in, none has `is_admin` true, the audit is empty, and `GET /api/admin/users` returns 403 for each

#### Scenario: Recovery with zero Administrators
- **WHEN** no Administrator exists and `grant-admin` is run for an Allowed user
- **THEN** that person can then open the Admin page

#### Scenario: Runbook
- **WHEN** the deploy runbook is read
- **THEN** it states that the first Administrator must be created from the command line after deploy

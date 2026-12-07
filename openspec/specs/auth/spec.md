# auth Specification

## Purpose

Who may use the app: Google sign-in limited to an allow list, and the protections on every API call.

## Requirements

### Requirement: Google sign-in
The system SHALL authenticate users with Google OpenID Connect (authorization code flow with PKCE and
state) and SHALL create a session only for a verified email.

#### Scenario: Successful sign-in
- **WHEN** a user completes Google sign-in with a verified email that is on the allowlist
- **THEN** `GET /api/me` returns 200 with that email and the session cookie is HttpOnly and SameSite=Lax

#### Scenario: Email not on the allowlist
- **WHEN** Google returns a verified email that is not on the allowlist
- **THEN** the callback redirects to the app with `?error=not_allowed` and `GET /api/me` returns 401

#### Scenario: Unverified email or bad state
- **WHEN** the callback receives an unverified email, an invalid id_token, or a state that does not match
- **THEN** no session is created and `GET /api/me` returns 401

### Requirement: Protected API
The system SHALL reject every `/api/*` call except `/api/health` without a valid session, and SHALL
reject state-changing calls that lack the `X-Requested-With: midas-web` header.

#### Scenario: Unauthenticated call
- **WHEN** `POST /api/reports/weekly` is called without a session
- **THEN** the response is 401 `{"error": {"code": "UNAUTHENTICATED", "message": "..."}}` and no A2A call is made

#### Scenario: Missing CSRF header
- **WHEN** a signed-in user calls `POST /api/reports/weekly` without the header
- **THEN** the response is 403 with code `CSRF`

### Requirement: Sign-out
The system SHALL let a signed-in user end their session.

#### Scenario: Logout
- **WHEN** a signed-in user calls `POST /auth/logout`
- **THEN** the session is cleared and `GET /api/me` returns 401

### Requirement: Administrator role
The system SHALL hold the **Administrator** role on each **Allowed user**'s entry in the **Allow list**,
SHALL default it to off, and SHALL check it on every request that needs it, so that granting or revoking
it takes effect on the person's next request without signing in again.

#### Scenario: Migration leaves everyone non-admin
- **WHEN** the schema migration runs against a database that already has Allowed users
- **THEN** every existing Allowed user is not an Administrator and can still sign in

#### Scenario: New entries default to non-admin
- **WHEN** a person is added without the administrator option
- **THEN** they are not an Administrator

#### Scenario: Revoked while signed in
- **WHEN** a signed-in Administrator's role is revoked and they call `GET /api/admin/users`
- **THEN** the response is 403 with code `FORBIDDEN`, without signing in again

#### Scenario: Granted while signed in
- **WHEN** a signed-in non-administrator is granted the role and calls `GET /api/admin/users`
- **THEN** the response is 200, without signing in again

### Requirement: Current user reports Administrator status
`GET /api/me` SHALL include a boolean `is_admin` that is true only when the signed-in person is an
Administrator at the time of the request.

#### Scenario: Administrator
- **WHEN** a signed-in Administrator calls `GET /api/me`
- **THEN** the response is 200 with their email and `"is_admin": true`

#### Scenario: Non-administrator
- **WHEN** a signed-in Allowed user who is not an Administrator calls `GET /api/me`
- **THEN** the response is 200 with `"is_admin": false`

#### Scenario: Not signed in
- **WHEN** `GET /api/me` is called without a session
- **THEN** the response is 401 and contains no `is_admin`

### Requirement: Administrator-only API
Every `/api/admin/*` endpoint SHALL require a valid session (401 `UNAUTHENTICATED` otherwise), SHALL
require the caller to be an Administrator (403 `FORBIDDEN` otherwise, never 401, so the user is not
signed out), and SHALL require the `X-Requested-With: midas-web` header on state-changing calls (403
`CSRF` otherwise). Authentication is checked first, then the Administrator check, then CSRF.

#### Scenario: Unauthenticated
- **WHEN** `GET /api/admin/users` is called without a session
- **THEN** the response is 401 with code `UNAUTHENTICATED`

#### Scenario: Non-administrator reads
- **WHEN** a signed-in non-administrator calls `GET /api/admin/users` or `GET /api/admin/audit`
- **THEN** the response is 403 with code `FORBIDDEN`, no data is returned, and their session stays valid (`GET /api/me` still returns 200)

#### Scenario: Non-administrator writes
- **WHEN** a signed-in non-administrator calls `POST /api/admin/users` with the CSRF header
- **THEN** the response is 403 with code `FORBIDDEN` and the Allow list is unchanged

#### Scenario: Missing CSRF header on a write
- **WHEN** a signed-in Administrator calls `POST /api/admin/users` without the `X-Requested-With` header
- **THEN** the response is 403 with code `CSRF` and the Allow list is unchanged

#### Scenario: Administrator with the header
- **WHEN** a signed-in Administrator calls `GET /api/admin/users`
- **THEN** the response is 200 with every Allowed user's email and Administrator status

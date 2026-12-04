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

# Proposal

## Why
The **Allow list** can only be changed by someone who can run a command against the database, and
nothing records who changed it. An **Administrator** should manage access in the browser and be able
to see the **Access audit**.

This settles the open "admin page" decision in `openspec/changes/postgres-store` (design.md,
"Decisions for the owner"): the answer is yes, with an administrator role. That change is left
untouched; this one builds on its database-backed allow list (`allowed_users`) and management command.
Decision record: `docs/adr/0004-administrator-role-on-the-allow-list.md`. Brief: `docs/briefs/admin-page.md`.

## What Changes
- New **Administrator** role held on the **Allow list** entry (`is_admin`, default false), checked on
  every request. Everyone is non-admin after the migration; the first Administrator is made with the
  command line.
- New **Admin page** at `/admin`, with a nav link, visible only to Administrators. It can add an
  **Allowed user** (optionally as Administrator), perform a **Removal**, grant or revoke the
  Administrator role, and show the last 50 **Access audit** entries read-only. Remove and revoke ask
  for confirmation.
- New `/api/admin/*` endpoints: signed-in, Administrator-only (403 otherwise), CSRF-protected writes.
- `GET /api/me` gains `is_admin`.
- New **Access audit**: insert-only record of every add, removal, grant and revoke; command-line
  changes are recorded with actor `cli`.
- Last-Administrator guard: no change may take Administrators from 1 to 0 (0 to the first is allowed);
  the page also refuses self-removal and self-demotion. Safe under concurrent requests.
- Command line gains `add --admin`, `grant-admin`, `revoke-admin`; all its changes use the same guard
  and audit as the page.
- Schema migration adds the role column and the audit table. No feature flag: the role is the gate.

## Capabilities
- New: `admin-page` (Admin page, Allow list changes, last-Administrator guard, Access audit, command line).
- Changed: `auth` (Administrator role, Administrator-only API, `is_admin` on `/api/me`). Added
  requirements only, so it does not collide with the `auth` delta in `postgres-store`.

## Impact
- Touches sign-in/authorisation and a database migration, both high-risk paths: full review panel and
  critic; draft PR.
- Frontend: new route, nav link and page, following `Watchlist.tsx` patterns.
- Runbook: after deploy there are zero Administrators until someone runs `grant-admin` (or
  `add --admin`) from the command line.
- Rollback needs care: migrations are append-only and the app refuses a newer database.
- Risk: a bug could lock everyone out of administration or open the page too widely.

## Out of scope
Job, price-freshness or health views; editing or deleting reports or watchlists; settings or flags;
other roles; invitations, email or approval flows; audit export, search or retention; purging a
removed person's data.

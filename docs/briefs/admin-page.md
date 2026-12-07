# Brief: admin page (major track)

Goal: an **Administrator** manages the **Allow list** in the browser instead of the CLI, and can
read the **Access audit**. Terms: GLOSSARY.md. Decision record: docs/adr/0004.

Decisions
- Role: `allowed_users.is_admin` (default false); checked on every request. First administrator via
  CLI (`add --admin`, `grant-admin`, `revoke-admin`); migration step 5 leaves everyone non-admin.
- Page: `/admin` route and nav link shown only to administrators (`/api/me` gains `is_admin`);
  others are redirected to `/`. Actions: add (email + optional admin), remove, grant/revoke admin.
- API: `/api/admin/*` needs `require_user`, an admin check and CSRF on writes; non-admin gets 403
  (not 401, which signs the user out).
- Email: shared `normalise_email`/`is_email`; adding an existing address gives "already on the list".
- Lock-out: one store function (guard + change + audit, one transaction) used by page and CLI.
  Refuses any change taking administrators from 1 to 0 (0 to first is allowed); page also refuses
  self-removal and self-demotion. Returns 409.
- Audit: insert-only table (actor, action add|remove|grant_admin|revoke_admin, target, time); CLI
  actor is `cli`; page shows the last 50, read-only. No export, search or retention.
- Removal ends access on the next request; reports and watchlist are kept (return on re-add).
- UI confirms remove and revoke with `window.confirm`; follow Watchlist.tsx patterns.
- No feature flag (the role is the gate). Draft PR; full panel and critic (auth/migration paths).
- `postgres-store` left untouched; proposal notes this settles its open "admin page" decision.

Out of scope
- Job, price-freshness or health views; editing/deleting reports or watchlists; settings or flags;
  other roles; invitations, email or approval flows; audit export/search/retention; data purge.

Open risks
- Concurrent requests racing the last-administrator guard: needs a row lock or serialisable check.
- New high-risk auth path and migration: a bug could lock everyone out or open the page too wide.
- Zero administrators after deploy until someone runs the CLI: the runbook must say so.
- Migration is append-only and the app refuses a newer database: rollback needs care.

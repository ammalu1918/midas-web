# Design

Builds on the database-backed **Allow list** (`allowed_users`, schema version 4, store in
`backend/midas_web/store.py`). Decision record: `docs/adr/0004-administrator-role-on-the-allow-list.md`.
No further ADR: the hard-to-reverse choices (flag on the allow list, insert-only audit, one guarded store
function, CLI as recovery) are all in 0004; everything below is reversible detail.

## 1. Migration (schema version 5)
Append one script to `_MIGRATIONS` (never edit released ones). It is written to be **idempotent**, so a
rollback that only removes the version row (section 8) can be re-deployed:

```sql
ALTER TABLE allowed_users ADD COLUMN IF NOT EXISTS is_admin boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS access_audit (
    id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at     timestamptz NOT NULL DEFAULT clock_timestamp(),
    actor  text NOT NULL,                      -- a lower-case email, or 'cli' (never an email: no '@')
    action text NOT NULL CHECK (action IN ('add', 'remove', 'grant_admin', 'revoke_admin')),
    target text NOT NULL                       -- lower-case email; no foreign key, so it outlives a Removal
);
CREATE OR REPLACE FUNCTION access_audit_insert_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'access_audit is insert-only'; END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS access_audit_rows ON access_audit;
CREATE TRIGGER access_audit_rows BEFORE UPDATE OR DELETE ON access_audit
    FOR EACH ROW EXECUTE FUNCTION access_audit_insert_only();
DROP TRIGGER IF EXISTS access_audit_truncate ON access_audit;
CREATE TRIGGER access_audit_truncate BEFORE TRUNCATE ON access_audit
    FOR EACH STATEMENT EXECUTE FUNCTION access_audit_insert_only();
```
- Adding a column with a constant default is a metadata-only change: all existing entries are
  non-admin and keep signing in; the audit starts empty; no Administrator is created.
- The trigger is the database-level "insert-only" (scenario *Insert-only*). The app's role owns the
  table and could drop the trigger; that is accepted (whoever can do that controls the database, as in
  postgres-store decision 8). `DROP SCHEMA ... CASCADE` in the test fixture removes it with the table.
- Newest-first reads use `ORDER BY id DESC LIMIT 50` (identity is monotonic); no extra index needed
  for a table that only grows by hand-made changes.
- The migration runs under the existing schema advisory lock (`_SCHEMA_LOCK`).

## 2. Store: one function for every change
All changes to the Allow list go through three `ReportStore` methods; the old unaudited `allow` and
`disallow` are **removed** so no other path exists. The page and the CLI both call them.

```python
class AccessError(StoreError):          # code: INVALID_EMAIL | ALREADY_ON_LIST | NOT_FOUND | SELF_CHANGE | LAST_ADMIN
    code: str; message: str

def add_user(self, email: str, *, is_admin: bool = False, actor: str) -> AllowedUser
def remove_user(self, email: str, *, actor: str) -> AllowedUser          # returns the removed entry
def set_admin(self, email: str, is_admin: bool, *, actor: str) -> tuple[AllowedUser, bool]  # (entry, changed)
def users(self) -> list[AllowedUser]                                      # AllowedUser(email, is_admin), by email
def role(self, email: str) -> bool | None                                 # None = not on the list, else is_admin
def recent_audit(self, limit: int = 50) -> list[AuditEntry]               # newest first
```
`actor` is the signed-in email, or the literal `"cli"` (the CLI passes it). `is_allowed(email)` stays and
is `role(email) is not None`; `allowed()` stays (emails only, used by the startup warning and tests).

Each mutator runs in **one transaction** (`self._db()`, which already commits or rolls back as a unit):
1. `SELECT pg_advisory_xact_lock(_ACCESS_LOCK)` (new constant, distinct from `_SCHEMA_LOCK`). This
   serialises every access change, so the guard's count cannot go stale. A row lock on the
   administrator rows was rejected: it would not cover "no administrators to the first", and the lock
   is held only by these rare writes, never by reads such as `role()`. Under READ COMMITTED each
   statement after the lock sees the other transaction's committed result.
2. Rules, in this order (first failure wins, nothing is written):
   1. normalise (`normalise_email`); for `add_user` validate with `is_email` -> `INVALID_EMAIL`.
      A NUL character or a malformed address given to remove/set is simply `NOT_FOUND` (PostgreSQL text cannot hold NUL).
   2. **self-change**: `remove_user` or `set_admin(False)` where `actor` equals the target (compared after
      normalising) -> `SELF_CHANGE`. `"cli"` has no `@`, so it can never equal a target: the rule is
      automatically page-only and needs no flag. It runs before the not-found and last-administrator checks
      (scenario *Sole Administrator removes themselves on the page*).
   3. `add_user`: already present -> `ALREADY_ON_LIST` (existing row untouched, including `is_admin`);
      `remove_user`/`set_admin`: absent -> `NOT_FOUND`.
   4. **last Administrator**: if the change takes the target off the Administrators (removal of an
      administrator, or `set_admin(False)` on one) and `SELECT count(*) FROM allowed_users WHERE is_admin`
      is 1 -> `LAST_ADMIN`. 0 -> first, and 2 -> 1, are allowed.
   5. `set_admin` to the value already held: return `(entry, False)`, write **no** audit row.
3. Apply the change (`INSERT` / `DELETE` / `UPDATE`) and `INSERT INTO access_audit (actor, action, target)` in
   the same transaction. If the audit insert raises, the whole transaction rolls back (scenario *Audit
   failure undoes the change*) and the caller gets the database error (HTTP 500 `INTERNAL`; CLI non-zero).

A Removal deletes only the `allowed_users` row; `reports` and `watchlist` are keyed by owner email with no
foreign key, so they are untouched and reappear on re-add.

## 3. Reading the role on every request
`role()` is one indexed primary-key query, replacing the `is_allowed` query in `require_user`: no extra
round trip, no caching, so grant/revoke/removal apply on the next request (as the allow list already does).
`backend/midas_web/api.py`:
- internal `_session(request) -> tuple[str, bool]`: 401 `UNAUTHENTICATED` unless the session email is on the
  list; returns `(email, is_admin)`.
- `require_user(request) -> str` keeps its signature (uses `_session`).
- `require_admin(request) -> str`: `_session`, then 403 `FORBIDDEN` ("Administrators only.") if not admin.
  403, never 401: the frontend signs out only on 401.
- `require_admin_csrf(request) -> str`: `require_admin`, then `require_csrf`. Order is
  authentication, Administrator, CSRF (per spec). FastAPI resolves dependencies before validating the body,
  so a non-administrator sending a bad body still gets 403, not 422.
- `GET /api/me` (in `auth.py`) returns `{"email": ..., "is_admin": <bool>}` from `_session`.
- `403 FORBIDDEN` already exists in `_DEFAULT_CODES`; `CSRF` is set explicitly. Store `AccessError` codes
  map in `admin.py` (section 4).

## 4. Endpoints (`backend/midas_web/admin.py`, `build_admin_router()`, included in `main.py`)
All under `/api/admin`, reads depend on `require_admin`, writes on `require_admin_csrf`. Errors use the
existing `{"error": {"code", "message"}}` shape through `api_error`. The PM's endpoint list and codes are
confirmed as written; the table adds the exact bodies.

| Call | Success | Errors |
|---|---|---|
| `GET /api/admin/users` | 200 `{"users": [{"email", "is_admin"}]}` by email | 401, 403 |
| `POST /api/admin/users` body `{"email": str, "is_admin": bool = false}` | 201 `{"email", "is_admin"}` | 422 `VALIDATION_ERROR` (invalid/empty email, malformed body), 409 `ALREADY_ON_LIST` |
| `DELETE /api/admin/users/{email}` | 200 `{"email"}` | 404 `NOT_FOUND`, 409 `SELF_CHANGE`, 409 `LAST_ADMIN` |
| `PUT /api/admin/users/{email}/admin` body `{"is_admin": bool}` (strict boolean) | 200 `{"email", "is_admin"}` | 404 `NOT_FOUND`, 409 `SELF_CHANGE`, 409 `LAST_ADMIN`, 422 |
| `GET /api/admin/audit` | 200 `{"entries": [{"id", "actor", "action", "target", "at"}]}`, newest first, at most 50 | 401, 403 |

- Messages: "already on the list", "not on the list", "That is not an email address.", a `SELF_CHANGE`
  message ("You cannot remove yourself or revoke your own administrator role."), a `LAST_ADMIN` message
  ("There must be at least one administrator."). The page shows `error.message`.
- `INVALID_EMAIL` from the store maps to 422 `VALIDATION_ERROR` (the code the PM listed); the
  duplicate-add message is the same text the CLI prints.
- The path parameter is declared `{email:path}` so an address containing `/` still routes (the ASGI server
  decodes `%2F` before routing). The client sends `encodeURIComponent(email)`.
- `/api/admin/audit` has only a GET route, so `POST/PUT/PATCH/DELETE` already answer 405
  `METHOD_NOT_ALLOWED` through the existing handler; a test pins it. (As for every route today, method
  mismatch is answered before authentication; the response reveals nothing but the method.)
- Blocking store calls run via plain `def` route handlers (FastAPI threadpool), as `watchlist.py` does.
- Actor is the session email (already lower-case from sign-in).

## 5. Command line (`backend/midas_web/users.py`)
Subcommands: `list`, `add [--admin] <email>`, `remove <email>`, `grant-admin <email>`, `revoke-admin <email>`.
All call the store methods above with `actor="cli"`; the CLI keeps no rules of its own.
- Refusal (`AccessError`): print `"<message> (<CODE>)"` to stderr, e.g. `already on the list (ALREADY_ON_LIST)`,
  exit 1; `INVALID_EMAIL` exits 2 as today. Success prints `added`, `removed`, `granted`, `revoked`
  (`granted`/`revoked` print `unchanged` when `changed` is false).
- **Behaviour change:** `add` for an existing address used to print "already allowed" and exit 0; it now exits
  non-zero (spec: *Invalid and duplicate email*). `list` marks administrators (`a@x.com (admin)`) so the
  runbook can verify the first Administrator; this is not a spec scenario.
- Existing database-down handling (`StoreError` -> exit 1) is unchanged.
- Test fixtures (`conftest.py`) seed `allowed_users` with plain SQL, not the audited methods, so the audit starts empty.

## 6. Startup
`create_app_from_env` already warns on an empty allow list. Add: if the list is not empty and has no
Administrator, log a warning that names the remedy (`python -m midas_web.users grant-admin <email>`). Never
logs an email. Startup still succeeds: zero Administrators only blocks the Admin page, not sign-in.

## 7. Frontend
- `api/client.ts`: `Me` gains `is_admin: boolean`; add `apiPut`/`apiDelete` beside `apiGet`/`apiPost`
  (the shared `request` already sets `X-Requested-With` on non-GET); typed functions `getAdminUsers`,
  `addAdminUser`, `removeAdminUser`, `setUserAdmin`, `getAudit`.
- `auth/AuthContext.tsx`: signed-in state gains `isAdmin` (`me.is_admin === true`, so old `/api/me`
  mocks without the field mean non-admin). `handleApiError` also sets `isAdmin` false on 403 `FORBIDDEN`
  (a role revoked during the session), which hides the link and redirects the page; it still signs out
  only on 401.
- `components/RequireAdmin.tsx` (modelled on `RequireAuth`): loading -> "Loading…", not admin ->
  `<Navigate to="/" replace />`, else `<Outlet />`. In `App.tsx` it wraps `<Route path="/admin">` inside the
  `RequireAuth` > `Shell` routes, so a signed-out visitor gets the normal `/login` redirect. `/` already
  redirects to `/weekly`. No admin data is requested before the check passes, since the page is not
  mounted for non-administrators.
- `components/Shell.tsx`: an `Admin` `NavLink` (title "Admin", icon `⚙`) after Token costs, rendered only
  when `state.status === 'signedIn' && state.isAdmin`.
- `pages/Admin.tsx`, patterned on `Watchlist.tsx` (`handleApiError`, one `error` string, a `busy` flag so
  one change is in flight at a time). Loads users and audit; after every successful change it reloads both
  (so the audit refreshes). Add form: email input and an "Administrator" checkbox; the error text is the
  API `message`. Each row has Remove and Grant admin / Revoke admin buttons; Remove and Revoke call
  `window.confirm` first and send nothing on cancel; Grant does not confirm. The signed-in
  Administrator's own row (compared in lower case) has no Remove or Revoke button. The audit is a
  read-only table with an empty state; no edit, delete, export, search or paging controls.
- Tests follow `Watchlist.test.tsx` (MSW handlers, `MemoryRouter`, `App` rendered at `/admin`;
  `vi.spyOn(window, 'confirm')`).

## 8. Rollout, rollback, and the zero-administrators runbook
**Deploy** (document in README "Who may sign in"):
1. Back up: `pg_dump` as in the README.
2. Deploy. Startup applies migration 5 under the schema lock. Everyone keeps signing in.
3. **There are no Administrators after deploy**, so `/admin` and `/api/admin/*` answer 403 to everyone and
   the nav link is hidden. Create the first one from the command line:
   `python -m midas_web.users grant-admin you@example.com` (or `add --admin new@example.com`), then
   `python -m midas_web.users list` shows `(admin)` next to them. They see the Admin link on their next page load.
4. The startup warning (section 6) reminds the operator until one exists.

**Lock-out recovery.** The guard makes zero Administrators unreachable from the app, but the table can still
reach zero if the database is edited by hand or a rollback and a re-deploy interleave. Recovery is always the
same command: `grant-admin <email>` (allowed from zero). If the person is not on the list, `add --admin <email>`.

**Rollback.** Migration 5 only adds a column and a table, so old code works with them present, but old code
refuses a schema newer than it knows (`Database schema 5 is newer than this version supports`).
1. `pg_dump` first (the audit rows are not recoverable otherwise).
2. Revert the merge and redeploy the previous version.
3. Restore the schema version: `DELETE FROM schema_version WHERE version = 5;`
   Leave `is_admin` and `access_audit` in place: the old code ignores them, and the idempotent migration
   re-applies cleanly on the next deploy, keeping the audit and roles.
4. While old code runs, changes made by its CLI are **not audited** and there is no Admin page; the
   `is_admin` flags are kept and take effect again after the next deploy.
5. To remove the feature entirely instead: after step 3, `DROP TABLE access_audit;` (after the dump) and
   `ALTER TABLE allowed_users DROP COLUMN is_admin;`, and also `DROP FUNCTION access_audit_insert_only();`.
No feature flag: the role is the gate, and with no Administrator the feature is inert.

## 9. Risks and how the design answers them
- **Race on the last Administrator:** advisory lock + count inside one transaction; proven by a two-thread test
  on a real PostgreSQL (the repo's tests already use one).
- **Page opened too widely:** one dependency (`require_admin_csrf`/`require_admin`) on the router, tested for
  every endpoint with unauthenticated, non-administrator and CSRF-less callers.
- **Lock-out / zero Administrators:** guard in the store, runbook, startup warning, CLI recovery.
- **Stale role in the UI:** the API is the authority and re-checks every request; the UI hides the link only
  as a convenience and reacts to 403.
- **Existing tests:** `allow`/`disallow` removal touches `conftest.py`, `test_postgres.py` and `users.py`;
  they move in the same task as the removal so the suite stays green.

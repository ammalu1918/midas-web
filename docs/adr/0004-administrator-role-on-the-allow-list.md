# 0004: Administrators are a flag on the allow list, managed in the browser, with an append-only audit

Status: accepted. Amends 0003 (which left the allow list to the command line only).

The allow list could only be changed by someone who can run a command against the database. To let
people manage it from an admin page, the role is a column on `allowed_users` (`is_admin`, default
false), not an `ADMIN_EMAILS` environment variable: access data stays in one table and changes
without a redeploy. The role is checked on every request, as the allow list already is, so removing or
demoting someone takes effect at once. Every change to the list or to the role is written to an
insert-only audit table in the same transaction as the change. The first administrator is created
with the command line, which stays as the recovery path.

Considered: an environment variable of admin emails (no migration, but needs a redeploy and a second
place to look); no audit (cheaper, but access changes are what an owner later needs to trace).

Consequences: a schema migration; the admin check is a new high-risk auth path. One store function
does the guard, the change and the audit entry in one transaction, and both the page and the command
line use it. It refuses any change that would take the administrators from one to zero (going from
none to the first is allowed), and the page also refuses self-removal and self-demotion. Command-line
changes are audited with the actor `cli`. Removing someone ends their access on their next request
and deletes none of their reports or watchlist, which return if the address is added again.

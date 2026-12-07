# Midas web

A web app for running Midas stock research and keeping the saved results. Access is limited to people on an allow list.

## Language

**Allow list**:
The set of people who may sign in. Whoever is not on it is refused, whatever their Google account says.
_Avoid_: Whitelist, user table, access list

**Allowed user**:
A person on the **Allow list**, identified by email address.
_Avoid_: Account, member

**Removal**:
Taking someone off the **Allow list**. It ends their access and keeps their saved reports and watchlist, which return if they are added again.
_Avoid_: Delete user, deactivate, ban

**Administrator**:
An **Allowed user** who may change the **Allow list** and read the **Access audit**. The role is held on the person's entry in the **Allow list**.
_Avoid_: Admin user, superuser, owner

**Access audit**:
The append-only record of every change to the **Allow list** and to who is an **Administrator**: who made it, what changed, and when. Entries are never edited or deleted.
_Avoid_: Audit log, history, activity log

**Admin page**:
The page where an **Administrator** manages the **Allow list** and reads the **Access audit**. It manages access only, not reports, prices or jobs.
_Avoid_: Dashboard, console, back office

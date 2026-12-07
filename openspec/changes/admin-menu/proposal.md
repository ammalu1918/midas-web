<!-- sdlc-track: minor -->
# Change: Admin is a menu with Users and Audit pages

## Why
The one Admin page mixes managing people with reading the audit. The owner wants a drop-down with a Users page.

## What Changes
- "Admin" in the navigation opens a menu with Users (`/admin/users`) and Audit (`/admin/audit`); it stays open
  on an admin page. `/admin` redirects to Users.
- Both pages link to each other. In the collapsed sidebar the Admin icon goes straight to Users.
- Each page loads only what it shows.

## Capabilities
- Changed: `admin-page`.

## Not in this change
Backend, permissions or new user features.

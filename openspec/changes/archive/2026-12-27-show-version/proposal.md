# Proposal

## Why

Users and operators cannot tell which build of midas-web is running. Reporting a problem or confirming a
deploy needs the version visible without opening the server.

## What Changes

- `GET /api/health` also returns the installed midas-web package version.
- The sidebar shows that version as `v<version>` in small muted text at its bottom.
- The version is fetched once when the sidebar mounts, is hidden while the sidebar is collapsed, and is
  omitted silently if the request fails.
- Already implemented on this branch; this change documents it as-is.

## Capabilities

### New Capabilities
- `service-health`: the unauthenticated health endpoint and the version it reports.

### Modified Capabilities
- `web-layout`: the sidebar shows the app version.

## Impact

- Backend: `/api/health` response gains a `version` field (additive, not breaking). Existing callers that
  read only `status` are unaffected.
- Frontend: `Shell` sidebar and its styles; one extra `/api/health` request per sidebar mount.
- Out of scope: build hash or date, showing the version on the sign-in page, a version in other
  endpoints, refreshing the version while the page stays open.

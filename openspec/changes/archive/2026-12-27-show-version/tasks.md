<!-- sdlc-track: minor -->
## 1. Backend: health reports version
- [x] 1.1 In `backend/midas_web/main.py` add `_app_version()` (installed `midas-web` package version, `"unknown"` on `PackageNotFoundError`) and return `{"status": "ok", "version": ...}` from `GET /api/health`. Verified by `backend/tests/test_health.py::test_health_is_open` and `::test_health_reports_a_version` (scenario "Version available": 200, keys exactly `status`/`version`, non-empty string) and `backend/tests/test_app_wiring.py` (health still open and `status == "ok"`).
- [x] 1.2 Add tests in `backend/tests/test_health.py` that assert `version` equals `importlib.metadata.version("midas-web")` and, with `midas_web.main.version` monkeypatched to raise `PackageNotFoundError`, that the response is 200 `{"status": "ok", "version": "unknown"}`. Proves scenarios "Version available" (exact value) and "Version unavailable"; currently only the shape is tested. Verify with `make test`.

## 2. Frontend: version in the sidebar
- [x] 2.1 In `frontend/src/api/account.ts` add `getHealth()` (`GET /api/health`, typed `{status, version?}`). Verified by `frontend/src/components/Shell.test.tsx` (both tests exercise it through the app).
- [x] 2.2 In `frontend/src/components/Shell.tsx` fetch `getHealth()` once in a mount effect and render `v<version>` (class `app-version`, styled muted/small in `frontend/src/styles.css`) at the bottom of the sidebar only when a version is known and the sidebar is not collapsed; swallow request errors. Verified by `Shell.test.tsx` "shows the version once the request returns and hides it when collapsed" (scenarios "Version shown", "Collapsed sidebar" hide step) and "shows nothing and still renders when the request fails" (scenario "Health request fails").
- [x] 2.3 Extend `frontend/src/components/Shell.test.tsx`: re-expand after collapsing and assert `v1.2.3` returns ("Collapsed sidebar"), and navigate to another page via a sidebar link while counting `/api/health` calls in the msw handler, asserting exactly one ("Fetched once"). Verify with `make test`.

## 3. Whole-change check
- [x] 3.1 `make build`, `make lint` and `make test` pass on commit c48a300.

## 4. Rework: review and critic findings (cycle 1)
- [x] 4.1 In `frontend/src/components/Shell.tsx` tolerate a 200 health response with an empty body (optional chaining; nothing shown, no unhandled rejection) and show nothing when the version is "unknown". Add tests in `Shell.test.tsx` for both (critic findings 1 and 2) and make the failure test assert `.app-version` is absent. Verify with `make test`.

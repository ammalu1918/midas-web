<!-- sdlc-track: major -->
## 1. Report history
- [x] 1.1 SQLite store with schema versioning and `MIDAS_WEB_DB` (`backend/midas_web/{store,config}.py`, tests, `.gitignore`). Proves: Restart.
- [x] 1.2 Read `paper-orders`, save completed jobs, background poller (`backend/midas_web/{a2a_client,jobs,main}.py`, tests). Proves: User leaves while it runs.
- [x] 1.3 History endpoints with ownership and delete (`backend/midas_web/reports.py`, tests). Proves: Another user's ticker report, Deleting a weekly report.
- [x] 1.4 History page and week comparison (`frontend/src/**`, tests). Proves: Comparing weeks.

## 2. Watchlist
- [ ] 2.1 Watchlist storage and endpoints (`backend/midas_web/**`, tests). Proves: Adding and removing, Limit.
- [ ] 2.2 Watchlist page (`frontend/src/**`, tests). Proves: Opening the watchlist.

## 3. Report settings
- [ ] 3.1 Settings in the weekly endpoint, cache key, per-user limit and `record_orders: false` for non-default runs (`backend/midas_web/{jobs,reports,a2a_client}.py`, tests). Proves: Default, Different settings, Out of range, Second run.
- [ ] 3.2 Shortlist and team controls on the weekly page, with the team cost notice (`frontend/src/**`, tests). Proves: Second run.

## 4. Track record
- [ ] 4.1 Polygon price client with cache and rate-limit handling (`backend/midas_web/prices.py`, config, tests, `.env.example`). Proves: No key, Rate limited.
- [ ] 4.2 Return calculation and endpoint (`backend/midas_web/performance.py`, tests). Proves: Computing a week, Missing price.
- [ ] 4.3 Track record page (`frontend/src/**`, tests). Proves: Computing a week, No key.

## 5. Delivery
- [ ] 5.1 README, end-to-end smoke test covering a saved report (`README.md`, `backend/tests/test_e2e_smoke.py`).

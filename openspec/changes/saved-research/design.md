# Design

## Decisions
1. **Storage: SQLite** through Python's `sqlite3`, at `MIDAS_WEB_DB` (default `backend/data/midas_web.db`,
   git-ignored). No new database server or ORM. Schema version kept in `PRAGMA user_version`. See ADR 0002.
2. **Saving reports:** a backend task polls unfinished jobs (every 15 s) so completion is saved without a
   browser. A job interrupted by a restart is lost, as today.
3. **Orders data:** the A2A client also reads the `paper-orders` artifact and stores it with the report.
   Picks, comparison and track record use that data; the markdown is never parsed.
4. **Prices:** the backend calls Polygon directly, the vendor midas already uses. A price lookup needs no
   agent or model call. Closes are fetched with `adjusted=true` for both entry and latest dates, so splits
   do not distort returns. SPY stands in for the S&P 500.
5. **API:** `GET /api/reports`, `GET|DELETE /api/reports/{id}`, `GET|POST /api/watchlist`,
   `DELETE /api/watchlist/{symbol}`, `GET /api/track-record`; `POST /api/reports/weekly` takes an optional
   `{shortlist, team}`. State-changing calls keep the session and CSRF checks.
6. **UI:** new sidebar pages History, Watchlist and Track record; settings sit on the weekly page.

## Dependencies on the midas repository
Both come from reading its current code:
- **Team runs reuse saved research.** Outcomes are stored per `(as_of, company)` regardless of the team
  flag, so a team run after a normal run in the same week returns the earlier research for the same names.
  Fix: include the team flag in that key.
- **Orders from different runs mix.** The `paper-orders` artifact returns every order stored for the date,
  so a second run with other settings can include picks from the first. Fix: return only this run's orders,
  and do not let non-default runs overwrite the week's paper orders.

Until both are fixed, the team control stays hidden, and track record uses only a week's first
default-settings report when no other settings ran before it.

## Risks
- Polygon plan limits and terms are not verified; caching reduces calls.
- Stored data includes users' emails and symbols; the database file needs the same care as `.env`.
- Returns exclude dividends, costs and stop-loss exits, so they are not a trading result. The page says so.

## Rollback
Revert the merge; the database file can be deleted. The A2A protocol is unchanged.

## Delivery order
History, then watchlist, then settings, then track record. Each is usable on its own.

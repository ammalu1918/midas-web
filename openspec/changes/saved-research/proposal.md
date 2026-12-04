## Why
Reports disappear when the web backend restarts, a user cannot compare weeks or keep a list of symbols,
the weekly report cannot be tuned, and there is no way to see how past picks have done.

## What Changes
- **Report history:** completed reports are saved and can be listed, opened, compared and (own ticker
  reports only) deleted.
- **Watchlist:** each user keeps up to 20 symbols and sees the latest saved report for each.
- **Report settings:** choose the shortlist size (1-20, default 10) and whether the agent team runs.
- **Track record:** compare the buy picks of saved weekly reports with SPY over the same dates, using
  daily closes from Polygon. No language model is involved.
- The backend gains a SQLite database and an optional `POLYGON_API_KEY`.

## Capabilities
- New: `report-history`, `watchlist`, `report-settings`, `track-record`.

## Impact
- First stored user data: report text, watchlists, cached prices.
- New outbound calls from the web backend to Polygon (symbols and dates only).
- Track record and the team setting depend on two fixes in the `midas` repository (see design.md).

## Out of scope
Scheduled or automatic reports, notifications, intraday prices, dividends, real or paper trade
management, sharing ticker reports between users, export of the database.

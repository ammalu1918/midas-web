## Why
The citation lists make reports hard to read, and a report does not show where a stock's price is now
or how it got there.

## What Changes
- Citation lists are no longer shown in report text (page, copy, download and print), and the stock
  page no longer shows the cited figures table. Saved reports and records are unchanged.
- Each name in a report, the stock page and a watchlist report show the latest daily close and a
  one-year price chart, from the existing price service.

## Impact
- New endpoint `GET /api/stocks/{symbol}/prices`, for signed-in users.
- More Polygon requests: up to one per name every six hours. Without a key, no charts are shown.
- A price refresh no longer shortens a longer cached series.

## Why

Users want to see how the market is doing while using the app.

## What Changes

- An index bar on every page: S&P 500, Dow and Nasdaq Composite, shown through SPY, DIA and ONEQ
  because the Polygon plan has no index data.
- A Market page with the day's 10 biggest gainers and losers among US common stocks priced at $5 or
  more with $20M or more traded, leaving out stocks that split that day.
- Both refresh every 15 minutes. Nothing is stored, and nothing feeds reports or picks.

## Capabilities

### New Capabilities
- `market-overview`: index proxies and daily movers.

## Impact

`GET /api/market` (signed-in users), new `market.py`, Market page and bar. No database or agent change.

# Change: Let the price chart's timeline be chosen

## Why
Every chart showed one year.

## What Changes
- Each price chart offers 1, 3 and 6 months and 1, 2 and 5 years, starting at one year.
- Longer histories are fetched only when asked for; the price, change and month-end table follow
  the timeline shown.

## Capabilities
- New: `price-charts`.

## Impact
- The prices endpoint takes `years` of 1, 2 or 5. No database change.
- The price plan holds about five years, so five years may begin a little later than asked.

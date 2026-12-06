# Change: Date the weekly report on the last completed Friday

## Why
Weekly reports were dated the Monday of the current week, so by the weekend they left out four days
of prices, and a rule report's planned buy date had already passed.

## What Changes
- The weekly `as_of` is the last Friday before today (UTC). One report per settings is reused until
  the next Friday is over.
- Pages say "as of <date>" instead of "week of <date>".

## Capabilities
- Modified: `weekly-report`.

## Impact
- Reports already saved keep their Monday dates.
- The first request for a new Friday runs the agent again; a balanced report costs tokens.

## Limits
- Refresh the agent's data after Friday's close before the first request, or the report is saved
  without Friday's prices.
- A holiday Friday is still the report date; the report then uses Thursday's close.

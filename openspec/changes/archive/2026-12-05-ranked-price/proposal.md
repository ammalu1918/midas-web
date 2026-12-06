# Change: Show the stock price in the ranked results

## Why
The ranked tables gave scores, stops and weights but not the price they refer to.

## What Changes
- Every ranked table has a "Last close" column: the price the call was made on, with its date.

## Capabilities
- New: `ranked-results`.

## Impact
- Frontend only. Saved reports that hold a price show it.

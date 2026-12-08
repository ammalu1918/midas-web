## Why

People want to practise with their own pretend money, apart from the momentum trial.

## What Changes

- A "My trades" tab on the Paper portfolio page: add and withdraw money, record buys and sells, edit
  or delete entries, holdings and value, the same deposits in SPY, and an estimated tax by year.
- The momentum trial is unchanged. No real orders.
- Database schema 6: a `paper_entries` table.

## Capabilities

### New Capabilities
- `paper-trades`: a person's own pretend portfolio.

## Impact

midas-web only. Older code refuses the newer schema.

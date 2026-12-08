## Why

Before putting money behind momentum's picks, we want evidence from weeks that no backtest has
seen: what following its picks and exit rules would actually have done.

## What Changes

- A **Paper portfolio** page: a pretend $10,000 that follows the saved momentum top 10 and its exit
  rules, with current holdings, past trades, value against SPY and the worst drop.
- A weekly job on this Mac that refreshes the agent's data and saves the momentum top 10, so weeks
  are not missed.
- No real orders and no broker connection. No model tokens. No database schema change.

## Capabilities

### New Capabilities
- `paper-portfolio`: replay of saved momentum picks under their exit rules.

## Impact

midas-web: new `portfolio.py`, `GET /api/portfolio`, a page, and a script for the weekly job.
midas: unchanged.

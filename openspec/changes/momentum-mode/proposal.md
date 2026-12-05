## Why
The agent can run a momentum mode, but the web app cannot ask for it.

## What Changes
- The weekly page has a Strategy list: Balanced (default) and Momentum. Long-term value and short-term
  value are listed but cannot be chosen, as the agent does not have them.
- Momentum runs have no agent team and record no paper orders. Each mode has its own saved weekly report
  and is compared only with itself.
- Momentum results say they are not validated and show each Buy's plan.
- The track record covers default balanced reports only.

## Impact
- Database schema 2 adds `reports.mode`. Earlier reports are balanced.
- Needs a midas agent with `momentum-mode`.

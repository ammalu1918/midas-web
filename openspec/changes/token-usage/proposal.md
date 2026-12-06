# Change: Add a token cost page

## Why
A user could not see what producing reports cost.

## What Changes
- The token count in the agent's record is validated and saved with each report.
- A "Token costs" page totals calls, tokens and estimated cost, for all time or this month, by report
  type and by report.
- It covers the reports the user may see, and says when totals are incomplete.

## Capabilities
- New: `token-costs`.

## Impact
- Needs the midas `token-usage` change. No database change.

## Limits
- Reports made before counting have no count. Failed runs and deleted reports are not included.

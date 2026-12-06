# Change: Show repeated-run scores

## Why
The midas agent now scores each thesis several times and says when a score is unstable, near a
threshold, or made without news. The web app should show this instead of hiding it.

## What Changes
- `report-data` accepts `scores`, `spread`, `near_threshold`, `unstable` and `data.news.reason`.
  All are optional, so older agents and saved reports still display.
- Ranked lists and the stock page show "Unstable" and "Near threshold" badges, and "News not used:
  <reason>". The stock page lists the runs and their spread.

## Capabilities
- New: `score-display`.

## Impact
- No database change. Needs the midas `repeatable-score` change to show anything new.

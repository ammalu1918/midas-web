## Why
Most names come out as Hold, and a report is long markdown. A reader cannot quickly see which names
rank highest, why, what changed since last week or where data was missing.

## What Changes
- Save the agent's `report-data` record with each report.
- Show every name ranked by score with its action, reason and data status badges.
- Show what changed since the previous week: new and dropped names, action changes, score moves.
- Add a page per stock: its saved history, latest cases and the figures cited.
- When midas reports unconfirmed headlines, show them as "unconfirmed, not used".

## Capabilities
- New: `decision-view`.

## Impact
- Database schema gains a column. No new agent calls: everything comes from saved reports.
- Needs midas `structured-results`; unconfirmed headlines need midas `news-corroboration`.
- Reports saved earlier have no record and show as text only.

## Out of scope
Holdings, preferences, alerts, scheduled runs, links to SEC filings, advice tailored to a user.

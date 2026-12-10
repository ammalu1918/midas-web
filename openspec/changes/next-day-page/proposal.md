## Why

The user wants to watch the next-day rule that midas studied and did not pass.

## What Changes

- A **Next day** page: the agent's current matches, their next-day record and an update button,
  with the failed result stated at the top. No Buy calls.
- `GET /api/next-day`, `POST /api/next-day/update`. Nothing is stored; no schema change.

## Impact

midas-web: `next_day.py`, two agent client calls, a page. Needs midas `next-day-list`.

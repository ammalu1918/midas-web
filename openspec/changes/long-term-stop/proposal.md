# Change: Show the stop-loss in long-term value reports

## Why
The agent now gives long-term value a stop-loss.

## What Changes
- Long-term value Buy and Hold tables have "Stop-loss" and "Distance to stop" columns. Earlier
  reports, saved without one, show a dash.

## Capabilities
- New: `long-term-stop`.

## Impact
- Goes with the midas `long-term-stop` change. Frontend only.

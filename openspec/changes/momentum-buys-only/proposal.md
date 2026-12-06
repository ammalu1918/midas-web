# Change: Show momentum reports as lists of Buys

## Why
The agent's momentum run now lists only Buys.

## What Changes
- A momentum report with no Holds or Sells shows no empty groups for them. Earlier reports that have
  them still show them.
- The plan note says a name missing from a later report is not by itself a reason to sell.

## Capabilities
- New: `momentum-mode`.

## Impact
- Goes with the midas `momentum-buys-only` change.

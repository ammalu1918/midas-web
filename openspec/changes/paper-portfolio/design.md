## Rules, fixed before the first result

- **Start:** $10,000 on the buy date of the momentum top 10 dated 2026-12-04.
- **Buying:** ten equal slots. Each week's Buys not already held fill free slots, best rank first,
  each with a tenth of the portfolio's value or the cash left, whichever is less.
- **Prices:** daily closes. A buy happens at the close of the report's buy date, or
  the first close after the report was saved if that is later. A sell happens at
  the close of the day after its rule is met.
- **Selling**, as the report's plan says:
  - a close at or below the trailing stop (the higher of the first stop and the same distance below
    the highest close since buying), checked daily;
  - at each week's end: the 12-month return (leaving out the last month) is not positive, or the
    close is below the 200-day average;
  - at each 4-week review: it no longer passes every Buy test.
- **Costs:** 1 bp commission and 5 bp slippage each way. Dividends, taxes and interest on cash are
  left out, for the portfolio and for SPY.
- **Benchmark:** $10,000 in SPY from the same day.

## The judgement, after 26 weeks

Consider real money only if the portfolio is ahead of SPY after costs **and** its worst fall from a
peak was no more than 20%. Passing is a reason to start small, not proof.

## How it is built

- The portfolio is recalculated from saved reports and Polygon closes each time, so nothing new is
  stored and a mistake can be corrected by fixing the calculation.
- The exit rules are repeated in midas-web from `midas/momentum.py`. A test fixes them; a change to
  midas's rules must be copied here.
- The weekly job runs Saturday morning: `midas/scripts/refresh.py`, then a momentum top 10 request
  to the agent, saved as the app saves any report.

## Risks

- The Mac must be on for the weekly job. A missed week means no new buys that week; sells still apply.
- Six months is short. It can catch a strategy that does badly, but cannot prove one is good.

# Change: Monthly outlook (ranges, base rates, scenarios, calibration)

## Why
Individual investors ask for a monthly forecast. A single-price prediction cannot be supported and would erode trust.
What can be done honestly is a range of normal outcomes, historical base rates, evidence-based scenarios with dated
catalysts, and a running check of how well the stated ranges and probabilities held up.

## What Changes
- **Ranges:** per name, compute a one-month expected range from volatility (realized, and options-implied where
  available), with the percentile bands shown (for example 16th to 84th and 5th to 95th).
- **Base rates:** per name and per score bucket, compute historical one-month outcomes (share of months up, average
  and median return, typical and worst drawdown) with sample sizes and the period used.
- **Scenarios:** an agent writes bull, base and bear cases from cited evidence only, each with the driver, the dated
  catalysts inside the month, and what would invalidate it. No numbers are produced by the agent.
- **Calibration:** each month compare stated ranges and any stated probabilities with what happened; show hit rates,
  and block probability statements until enough history shows they are calibrated.
- **Presentation:** a range bar and scenario block on each card, labelled "outlook, not a forecast", with flags for
  low evidence, unstable, and not validated.

## Impact
- Affected specs: outlook-ranges, outlook-scenarios, outlook-calibration, outlook-presentation (new).
- Affected code: new outlook module (code-computed numbers), scenario agent skill, card renderer, scorecard,
  persistence for outlook records, event calendar input.
- Depends on: add-weekly-review-product, add-paper-trading-and-validation, add-edgar-fundamentals-and-membership.

## Out of scope
- Point price targets and "predicted price" fields.
- Day-level forecasts and options strategies.

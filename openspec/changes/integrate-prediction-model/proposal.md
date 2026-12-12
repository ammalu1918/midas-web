# Change: Integrate the prediction model into the Midas weekly pipeline

## Why
A walk-forward prediction module exists (statistical base model plus a bounded agent adjustment, calibrated
out-of-sample). It runs only on synthetic data. It needs a real feature panel from the Midas store, a place in the
weekly run, persistence for later scoring, and report fields, without breaking point-in-time guarantees or the risk layer.

## What Changes
- Add `midas/prediction/model.py` (the existing module) and `midas/prediction/panel.py`, which builds the panel from
  the Store using only data with available_at on or before each date.
- Features per name and date: mom_12_1 (return from 252 to 21 trading days back), mom_3 (63 to 5 days back),
  vol_60 (60-day realized volatility), value (TTM EPS over price), quality (TTM net income over equity), all from
  split-adjusted-at-read-time prices and EDGAR facts as known at that date. Sector-neutral variants are optional.
- Label: forward excess return over the horizon (default 4 weeks) versus the configured benchmark, with next-bar
  entry and delisting exits, computed only for dates whose horizon has completed.
- Agent inputs: the manager's median thesis score and a confidence derived from evidence quality and score spread,
  both stored with the run (no future information).
- Add a `predict` step to `weekly_run` after the thesis step: run walk-forward, write predictions append-only,
  and expose expected excess return, probability, interval and abstain flag to the report and cards.
- The prediction never changes the Buy/Hold/Sell label, stops, targets or limits. It is an additional, labelled field
  until validation shows it should influence ranking.
- Score predictions after each horizon (IC, decile returns, calibration) and show them on the scorecard.

## Impact
- Affected specs: prediction-panel, prediction-pipeline, prediction-reporting (new).
- Affected code: new midas/prediction package, pipeline.py, store (predictions table), report and scorecard.
- Depends on: add-edgar-fundamentals-and-membership, make-thesis-repeatable, add-paper-trading-and-validation,
  add-weekly-review-product.

## Out of scope
- Letting predictions place orders or set position size.
- Intraday predictions.

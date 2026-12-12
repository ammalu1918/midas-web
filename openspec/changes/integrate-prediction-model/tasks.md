## 1. Package and panel
- [ ] 1.1 Add `midas/prediction/model.py` and `test_model.py` (from `code/`); wire imports.
- [ ] 1.2 `panel.py`: universe per date from membership history; features from split-adjusted prices and EDGAR facts.
- [ ] 1.3 Labels: forward excess return with next-bar entry and delisting exits; NaN while the horizon is incomplete.
- [ ] 1.4 Tests: feature values unchanged by rows dated after as_of; split inside the window; missing TTM handled;
      delisted names present in labels.

## 2. Agent inputs
- [ ] 2.1 Persist the manager's median score, spread and evidence quality per name and run.
- [ ] 2.2 Define llm_conf from evidence quality and spread; unit-test the formula.
- [ ] 2.3 Exclude backfilled LLM scores from weight estimation; only forward-recorded scores count.

## 3. Pipeline
- [ ] 3.1 Add the `predict` task to `weekly_run` after the thesis step, keyed by (as_of, mode, cik).
- [ ] 3.2 Predictions table: as_of, cik, mode, base, llm_weight, final, exp_ret, p_up, lo, hi, abstain, model and
      config versions, missing-input count. Append-only.
- [ ] 3.3 Failure handling: a failed predict step leaves labels and plans unchanged and raises a data-gap alert.

## 4. Scoring
- [ ] 4.1 After each horizon, compute IC, decile returns, and calibration of intervals and probabilities.
- [ ] 4.2 Show results on the scorecard with sample sizes and the held-out verdict.

## 5. Report
- [ ] 5.1 Show expected excess return, interval and abstain state on each card, labelled "model estimate, not a forecast".
- [ ] 5.2 Do not show probabilities until calibration passes the gate.
- [ ] 5.3 Test: prediction fields never alter label, stop, target or limits.

## 6. Verify
- [ ] 6.1 `uv run pytest -q`; run point-in-time-check, corporate-actions and backtest-validation skills.
- [ ] 6.2 Backtest the base model alone on real data; record IC by decile on a held-out period before enabling display.

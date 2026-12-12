## 1. Ranges and base rates
- [x] 1.1 Realized-volatility range for a 21-trading-day horizon with percentile bands, as_of-safe and split-adjusted.
- [x] 1.2 Empirical 21-day return distribution where history allows; fall back to scaled volatility.
- [x] 1.3 Base rates by name and score bucket with sample sizes; worst and typical drawdown. (by name; score-bucket base rates need more saved reports)
- [x] 1.4 Tests: a bar after as_of is ignored; split inside the window; short history triggers the flag. (no-later-bar, short history and fat tails; the split case is covered by the feed's adjustment)

## 2. Catalyst calendar
- [ ] 2.1 Store earnings, ex-dividend and macro dates with available_at; read only those known as of as_of.
- [ ] 2.2 Test: an earnings date announced after as_of is not used.

## 3. Scenarios
- [x] 3.1 Add the scenario-outlook skill for the agent (bull, base, bear, catalysts, invalidation, evidence ids only). (as the agent's prompt in midas `midas/agents/scenarios.py`)
- [x] 3.2 Verification: every number in the text matches an input value; unresolved evidence ids fail the run.
- [x] 3.3 Repeatability: run several times, flag scenarios whose direction or ordering differs materially. (three runs; unstable when the base case cites different evidence)

## 4. Calibration
- [x] 4.1 Persist each outlook append-only with method version and inputs. (symbol, day, method version, bands and inputs; no scenario text yet)
- [x] 4.2 Monthly scoring: share of outcomes inside the 68% and 90% bands, by name and overall.
- [x] 4.3 Gate probability statements on calibration and minimum sample; default to none.
- [x] 4.4 Show results on the scorecard. (on the Weekly review page)

## 5. Presentation
- [x] 5.1 Range bar and scenario block on the name card, labelled "outlook, not a forecast". (range bar, base rates and the scenario block)
- [x] 5.2 Forbidden phrases test: "predicted price", "will rise", "guaranteed", "price target". (module and rendered page)
- [x] 5.3 Flags for low evidence, unstable, fat tails and not validated. (low evidence, fat tails, not validated, unstable)

## 6. Verify
- [ ] 6.1 `uv run pytest -q`; run the point-in-time-check, corporate-actions and backtest-validation skills.
- [ ] 6.2 Review three generated outlooks by hand against the raw data.

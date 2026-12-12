## Decisions
- Panel builder is the only new code that reads the Store; the model module has no SQL and no I/O.
- Every feature is computed by a function with an explicit as_of argument. A shared test replays several past dates
  and asserts that adding rows dated after as_of does not change any feature value for that date.
- Prices are read raw and adjusted for splits with ex-date on or before the feature date (corporate-actions skill).
- Fundamentals use the latest known version per period (available_at filter and QUALIFY pattern); TTM requires four
  known quarters, otherwise the feature is missing and filled neutral with a missing-data flag.
- Missing features are filled with zero after cross-sectional z-scoring, and the prediction records how many inputs
  were missing; names with too many missing inputs abstain.
- Training window and horizon come from config. The latest date's label is unknown and is never used for training.
- Agent inputs: llm_score is the median of repeated thesis runs; llm_conf = evidence_quality factor times
  (1 - score spread normalized). Historical llm values exist only from paper-trading dates forward, so the agent
  weight stays at zero until enough genuine out-of-sample agent history accumulates. Backfilled LLM scores are not
  used for weight estimation because of training-data leakage.
- Predictions are stored append-only with the model version, config hash, feature snapshot id and weights, so any
  prediction can be reproduced.
- The universe for each date comes from membership history including delisted names; labels use the delisting exit.

## Risks
- Feature construction bugs create look-ahead. Mitigation: the replay test and the point-in-time-check skill.
- Overfitting through feature or parameter search. Mitigation: freeze the feature set before the held-out period,
  count variants tried, and report them with the verdict.
- Calibration looks good on short history. Mitigation: gate probability display on sample size.
- Users over-read an expected-return number. Mitigation: label, interval, abstain flag, and scorecard visibility.

## Open questions
- Benchmark for excess return: equal-weight universe or an index fund?
- Horizon default: 4 weeks, or align with each strategy mode?

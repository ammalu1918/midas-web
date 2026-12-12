## Decisions
- All numbers come from code. The scenario agent receives the computed range, base rates, catalyst dates and cited
  evidence, and returns text only. Any number it writes must match an input or the output fails verification.
- Range method: scale one-day volatility to the 21-trading-day horizon using realized volatility from a configured
  window (default 60 and 252 days, shown separately), with a note that real returns have fatter tails than a normal
  assumption. Percentile bands use the empirical distribution of past 21-day returns where history is long enough,
  otherwise the scaled normal. Implied volatility is used when a reliable source exists, and the source is recorded.
- Base rates use split-adjusted prices up to as_of only. Score-bucket base rates are computed from the paper-trading
  log and backtest verdicts, not from the full-sample data that included the model's tuning period.
- Probabilities are suppressed by default. A probability statement is allowed only after the calibration check shows
  stated frequencies match realized frequencies within a tolerance over a minimum sample.
- Catalyst calendar: earnings dates, ex-dividend dates and major macro dates with available_at on or before as_of.
- Each outlook is stored append-only with inputs, method version, and the scenario text, so it can be scored later.

## Risks
- Range methods understate tail risk. Mitigation: show the worst historical month and the empirical bands, and flag
  names with fat tails or recent gaps.
- Users may read scenarios as predictions. Mitigation: labelling, no price targets, and the calibration display.
- Short histories (recent IPOs, thin data) give unreliable ranges. Mitigation: low-evidence flag and wider ranges.

## Open questions
- Source for implied volatility, and its license.
- Minimum sample before probabilities are shown.

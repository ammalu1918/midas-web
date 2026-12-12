## ADDED Requirements

### Requirement: One-month expected range
The system SHALL compute, for each candidate, a one-month (21 trading day) expected range with percentile bands from
volatility, using only data available on or before as_of.

#### Scenario: Range uses only past data
- **WHEN** a bar exists dated after as_of
- **THEN** it has no effect on the computed range

### Requirement: Empirical bands with fallback
The system SHALL use the empirical distribution of past 21-day returns when at least the configured minimum history
exists, otherwise a scaled-volatility estimate, and SHALL record which method was used.

#### Scenario: Short history
- **WHEN** a name has less than the minimum history
- **THEN** the scaled estimate is used and the name is flagged low evidence

### Requirement: Base rates with sample sizes
The system SHALL compute the share of past months that were up, average and median monthly return, and typical and
worst monthly drawdown, for the name and for its score bucket, and SHALL show the sample size and period.

#### Scenario: Sample size shown
- **WHEN** a base rate is displayed
- **THEN** its sample size and period appear with it

### Requirement: Split safety
Ranges and base rates SHALL use prices adjusted only for splits with ex-date on or before as_of.

#### Scenario: Future split
- **WHEN** a split has an ex-date after as_of
- **THEN** the range is identical to a run without it

### Requirement: Tail awareness
The system SHALL show the worst historical month and flag names whose recent return distribution has fatter tails
than the configured threshold.

#### Scenario: Fat-tailed name
- **WHEN** a name's kurtosis or worst-month ratio exceeds the threshold
- **THEN** it is flagged and the worst month is displayed

# ranked-results Specification

## Purpose

TBD - created by archiving change ranked-price. Update Purpose after archive.

## Requirements

### Requirement: Price in ranked results
The ranked results SHALL show for each name the last close its call was made on, with its date, and a
dash where none is saved.

#### Scenario: Buy
- **WHEN** a Buy has a saved price of 100 on 2026-11-27
- **THEN** its row shows "100.00 (2026-11-27)"

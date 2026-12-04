## Why
The web app has no styling or consistent layout, so reports are hard to read and a user must open the
ticker page before typing a symbol.

## What Changes
- A dashboard layout for signed-in pages: side navigation, a top bar, and cards that hold the controls
  and the report. A matching sign-in page.
- A ticker search in the top bar that opens the ticker page with the symbol filled in. It never starts
  a report by itself, because a report costs agent time.
- Reports render markdown tables, and offer copy, download, print and jump-to-section controls.
- A theme choice (system, light, dark), a collapsible menu, recent ticker symbols and elapsed time
  while a report runs. Preferences and recent symbols stay in the browser.
- Add the `remark-gfm` dependency for tables.
- Stop tracking the build output in `frontend/dist`.

## Capabilities
- New: `web-layout`.

## Out of scope
Performance figures, recommendations, news or price data; backend or API changes; third-party branding,
fonts or assets.

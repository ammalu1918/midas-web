# Change: Choose the model from the weekly page

## Why
The owner wants to pick the agent's model from the web. A saved report would otherwise be reused
whichever model was asked for.

## What Changes
- The weekly page shows "Model" and, for an agent team, "Analyst model" selects, filled from the
  agent's public card (`x-midas-models`) through `GET /api/models`. They are left out when the
  agent offers no list.
- `POST /api/reports/weekly` accepts `model` and `analyst_model`. A model the agent does not offer
  is refused before any run; rules-based strategies take none.
- A report is kept per `(week, shortlist, team, mode, model, analyst model)`. A choice equal to the
  agent's own is stored as no choice so it shares that report. A run with a chosen model records no
  paper orders for the week, like other non-default runs.
- Reports and the history list show the models; the previous-week comparison uses the same models.

## Capabilities
- New: `model-choice`.

## Impact
- Needs the midas `model-select` change. Schema: two columns on `reports`, defaulting to no choice.

## Limits
- Any signed-in user may pick any model the agent lists; Opus costs about twice Sonnet.
- Haiku as a main model is unmeasured.

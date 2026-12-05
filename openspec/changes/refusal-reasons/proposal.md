## Why
Every refused report says "That ticker is not covered", including when the data is being refreshed or
is out of date. The agent now sends a reason code (midas change `on-demand-tickers`, task 2.1).

## What Changes
- A refused job shows this app's message for the agent's reason code. Agent text is never shown.
- An agent that sends no code, or an unknown one, gives the previous message.

## Impact
No API or database change.

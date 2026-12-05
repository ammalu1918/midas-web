## ADDED Requirements

### Requirement: Refusal reasons
A rejected job SHALL carry the app's message for the agent's reason code, and never the agent's text.

#### Scenario: Data being updated
- **WHEN** the agent rejects a task with reason `busy`
- **THEN** the job's message says the data is being updated

#### Scenario: No known code
- **WHEN** a rejected task has no code or an unknown one
- **THEN** the message says the ticker is not covered

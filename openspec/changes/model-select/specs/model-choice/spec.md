## ADDED Requirements

### Requirement: Models are chosen from what the agent offers
The app SHALL offer a model choice only from the list in the agent's card, and SHALL refuse a model outside it before any run.

#### Scenario: Agent offers no list
- **WHEN** the card has no usable model list
- **THEN** no choice is shown and a request naming a model is refused

#### Scenario: Rules-based strategy
- **WHEN** a momentum or long-term value report names a model
- **THEN** the request is refused

### Requirement: One report per choice of model
A weekly report SHALL be saved and reused per choice of model and analyst model. A choice equal to the agent's default SHALL be stored as no choice.

#### Scenario: Another model
- **WHEN** a report exists for the default model and Haiku is asked for
- **THEN** a new run starts and both reports are kept

#### Scenario: Default chosen explicitly
- **WHEN** the agent's default model is chosen
- **THEN** the existing default report is returned

### Requirement: The models are shown
Saved reports SHALL carry their models, and the history list SHALL name them.

#### Scenario: Listed
- **WHEN** a report made with Haiku is listed
- **THEN** its name includes the model

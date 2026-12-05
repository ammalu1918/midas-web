## ADDED Requirements

### Requirement: Stored allow list
The allow list SHALL be stored in the database and compared without regard to letter case.

#### Scenario: Added while running
- **WHEN** a person is added with the management command
- **THEN** they can sign in without a restart

#### Scenario: Removed while signed in
- **WHEN** a signed-in person is removed
- **THEN** their next API request returns 401

#### Scenario: Empty list
- **WHEN** the list is empty
- **THEN** nobody can sign in

### Requirement: Access denied without the database
The system SHALL NOT authorise anyone when the allow list cannot be read.

#### Scenario: Database lost while running
- **WHEN** the database becomes unreachable and a signed-in person calls the API
- **THEN** the response is 503, no data is returned, and `/api/health` still answers

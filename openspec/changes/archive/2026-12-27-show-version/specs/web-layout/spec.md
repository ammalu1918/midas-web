# web-layout Specification

## ADDED Requirements

### Requirement: Sidebar version
The frontend SHALL show the app version as `v<version>` in small muted text at the bottom of the sidebar,
using the version from `/api/health` fetched once when the sidebar mounts. It SHALL show nothing in that
place when the request fails or the sidebar is collapsed.

#### Scenario: Version shown
- **WHEN** a signed-in user opens any page and `/api/health` returns version `1.2.3`
- **THEN** the bottom of the sidebar shows `v1.2.3`

#### Scenario: Health request fails
- **WHEN** a signed-in user opens a page and the `/api/health` request fails
- **THEN** no version text is shown and the rest of the page works normally

#### Scenario: Collapsed sidebar
- **WHEN** the user collapses the sidebar
- **THEN** the version text is not shown, and it is shown again when the sidebar is expanded

#### Scenario: Fetched once
- **WHEN** the user navigates between pages within the signed-in layout
- **THEN** `/api/health` is not requested again

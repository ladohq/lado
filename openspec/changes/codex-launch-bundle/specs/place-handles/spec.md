## MODIFIED Requirements

### Requirement: A handle of another place is refused here

A seam's local implementation given a handle of a place other than the local one SHALL refuse it with an error naming the verb and the place, before it starts, runs or writes anything; a provider that does not render its launch SHALL be refused by name when its agent's folder is of another place.

#### Scenario: A handle of a test place
- **WHEN** `LocalBackend.launch`, a `LocalGitWorkspace` verb or `materialize` is given a handle of a test place
- **THEN** it raises the error naming the verb and the place, and nothing is started, run or written

#### Scenario: Codex at another place
- **WHEN** the launch of an OpenCode or Kilo agent is prepared with its folder at a test place
- **THEN** it is refused with an error naming the provider, and its launch_command is not called

#### Scenario: A Codex bundle at another place
- **WHEN** a Codex agent's rendered bundle is materialized with its folder or its working folder at a test place
- **THEN** materialize raises the error naming the verb and the place, and neither Codex nor any file write is started

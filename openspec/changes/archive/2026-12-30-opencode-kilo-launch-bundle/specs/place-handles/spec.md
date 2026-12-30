## ADDED Requirements

### Requirement: A seam refuses a handle of another place

A seam's local implementation given a handle of a place other than the local one SHALL refuse it with an error naming the verb and the place, before it starts, runs or writes anything.

#### Scenario: A handle of a test place
- **WHEN** `LocalBackend.launch`, a `LocalGitWorkspace` verb or `materialize` is given a handle of a test place
- **THEN** it raises the error naming the verb and the place, and nothing is started, run or written

#### Scenario: A Codex bundle at another place
- **WHEN** a Codex agent's rendered bundle is materialized with its folder or its working folder at a test place
- **THEN** materialize raises the error naming the verb and the place, and neither Codex nor any file write is started

#### Scenario: An OpenCode or Kilo bundle at another place
- **WHEN** an OpenCode or Kilo agent's rendered bundle is materialized with its folder or its working folder at a test place
- **THEN** materialize raises the error naming the verb and the place, and no file of its config or state folder is written

## REMOVED Requirements

### Requirement: A handle of another place is refused here

**Reason**: Its clause on a provider that does not render, and its scenario "Codex at another place" (which described OpenCode and Kilo), lost their subject: every provider renders, and a bundle of another place is refused at `materialize`. The rest of the rule stays, as "A seam refuses a handle of another place".

**Migration**: "A seam refuses a handle of another place" holds the rule and its scenarios, with OpenCode's and Kilo's bundles refused at `materialize`.

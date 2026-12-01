## MODIFIED Requirements

### Requirement: github.com is listed and added as any server

github.com SHALL be a row of Servers like any saved server, with the same panel, lines and
`Remove server`, and nothing of its own: no block, no "not signed in" state, no line about
a login outside LADO. Without an entry it SHALL not be listed.

#### Scenario: Taken over
- **WHEN** an earlier LADO took the GitHub login over and saved github.com as `octo`
- **THEN** Servers lists `https://github.com` `GitHub` `signed in as octo` among the other
  servers, and the page shows no other line about it

#### Scenario: Removed
- **WHEN** the human removes github.com
- **THEN** it is no longer listed, as any removed server

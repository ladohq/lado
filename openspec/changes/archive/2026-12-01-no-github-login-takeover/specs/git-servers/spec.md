## REMOVED Requirements

### Requirement: The GitHub login is taken over once

**Reason**: The human's decision (#9605): LADO never copies a GitHub token on its own; the
takeover copied the human's token into every new `LADO_HOME`, trial ones included.
**Migration**: Replaced by "LADO never saves a GitHub login it finds outside"; a github.com
server saved by an earlier takeover is kept as any saved server; add github.com in
Settings → Git servers or with `lado git-server add github.com --token`.

### Requirement: The takeover takes the token agents used

**Reason**: The takeover is removed (#9605).
**Migration**: Replaced by "LADO never saves a GitHub login it finds outside".

### Requirement: A takeover that could not read gh's login runs again

**Reason**: The takeover is removed (#9605): nothing reads `gh`'s login to save it.
**Migration**: None.

### Requirement: The takeover says what it did

**Reason**: The takeover is removed (#9605): no command or server prints its lines.
**Migration**: None.

### Requirement: The schema keeps the takeover's record

**Reason**: The takeover is removed (#9605): its record has no reader.
**Migration**: Replaced by "The schema drops the takeover's record".

## ADDED Requirements

### Requirement: LADO never saves a GitHub login it finds outside

No start of LADO (`lado ui`, `lado server`, `lado start`, the restart after `lado update`,
the container's start) and no launch of agents SHALL read the GitHub login outside LADO
(`GH_TOKEN` or `GITHUB_TOKEN` of any layer, `gh auth token`) to save it: a github.com server
and its token file SHALL come only from the human (Settings → Git servers, `lado git-server
add`). A github.com server saved before SHALL be kept as it is.

#### Scenario: A new LADO_HOME with a GitHub login around
- **WHEN** the UI server starts for the first time on a new `LADO_HOME` while the login
  shell sets `GH_TOKEN`, `/run/secrets/GH_TOKEN` holds a token and `gh` is logged in
- **THEN** `lado git-server list` lists no github.com, `<LADO_HOME>/git-servers/` holds no
  token, and the server's log has no line about a GitHub login

#### Scenario: A launch of agents
- **WHEN** `lado start` launches a session's agents on a `LADO_HOME` without a github.com
  server while `gh` is logged in
- **THEN** no github.com server is saved, and an agent's `gh auth status` says it is not
  logged in

#### Scenario: Taken over by an earlier LADO
- **WHEN** an earlier LADO took the login over as github.com signed in as `octo` and this
  LADO starts
- **THEN** github.com is listed signed in as `octo` with its token, login and author as
  before, and agents use its token

### Requirement: The schema drops the takeover's record

From schema 45 `lado.db` SHALL have no `github_takeover` table. A `lado.db` of schema 44
SHALL be upgraded with the table dropped and its git servers, their tokens and authors kept.

#### Scenario: Upgrading from schema 44
- **WHEN** a `lado.db` of schema 44 with a takeover record and a github.com server saved by
  it is upgraded
- **THEN** it is at schema 45 without `github_takeover`, github.com is kept with its token
  file, and `backups/lado.db.schema-44` holds the database as it was

#### Scenario: A new lado.db
- **WHEN** LADO makes `lado.db` in a new `LADO_HOME`
- **THEN** it is at schema 45 and has no `github_takeover` table

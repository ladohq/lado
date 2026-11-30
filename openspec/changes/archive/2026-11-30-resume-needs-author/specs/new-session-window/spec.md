## ADDED Requirements

### Requirement: The Resume window shows the note of a missing author

When nobody signs the session's agents' commits at its place, the Resume window SHALL show
the note of a missing author under Where, keep **Resume <name>** off and read `To start: set
the commit author.` in its footer. It SHALL ask the place's own check (`GET /api/folders`; a
project's session: `GET /api/project-launch`) when it opens, at Check again and on coming
back to the front; once somebody signs, it SHALL show `✓ Agents commit as <name>
<<email>>.` and turn the button on.

#### Scenario: A stopped session nobody signs
- **WHEN** neither LADO nor git knows an author and the human opens Resume for the stopped
  session `webapp`, whose repository has no author of its own
- **THEN** under Where stands `Agents need a name and email to sign their commits, and none
  is set yet.` with **Set it in Settings ↗** and **Check again**, **Resume webapp** is off and
  the footer reads `To start: set the commit author.`

#### Scenario: A session of a project
- **WHEN** the stopped session `shop-api` of the project `shop` is resumed, and only the
  project has an author
- **THEN** the window shows no note and **Resume shop-api** is on

#### Scenario: The author set meanwhile
- **WHEN** the note shows, the human saves LADO's author in Settings → Git servers in
  another tab and comes back
- **THEN** the window shows `✓ Agents commit as <name> <<email>>.` and **Resume webapp** is
  on

#### Scenario: Somebody signs from the start
- **WHEN** the session's repository has its own `user.name` and `user.email`
- **THEN** the Resume window shows no note about the author

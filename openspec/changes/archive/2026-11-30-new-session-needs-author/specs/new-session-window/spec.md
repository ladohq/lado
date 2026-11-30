## ADDED Requirements

### Requirement: Every place where nobody signs shows the note of a missing author

The New session window SHALL show the note of a missing author, with the start button off and
`set the commit author` in the footer, wherever nobody would sign the new session's agents'
commits: a repository's folder (in place of `✓ Ready`), a project's repository, and Clone
from URL (with the URL as the clone's remote, before the clone), as for New empty folder.
`GET /api/project-launch` and `GET /api/clone-target` SHALL carry `commit_author` as
`GET /api/folders` does.

#### Scenario: A recent repository nobody signs
- **WHEN** neither LADO nor git knows an author and the window opens on the recent place
  `~/workspace/webapp`, a repository without its own author
- **THEN** under Where stand `Branch main` and the note, no `✓ Ready`; **Start in webapp** is
  off and the footer reads `To start: set the commit author.`

#### Scenario: The repository's own author
- **WHEN** the repository's own git config names `Ann Lee <ann@example.com>` and nobody else
  signs
- **THEN** the window shows `✓ Ready · branch main` and no note

#### Scenario: A project's repository
- **WHEN** the window starts in the project `shop`'s repository `api` and neither the project,
  a git server of its remote, LADO nor git has an author
- **THEN** the note stands under the repository and **Start in Shop** is off

#### Scenario: Clone from URL
- **WHEN** Clone from URL has `https://github.com/acme/site.git` and nobody would sign the
  clone's commits
- **THEN** the note stands under Clone into and **Clone and start in site** is off, before
  any clone

### Requirement: The note of a missing author checks its own place again

Check again, and the window coming back to the front, SHALL ask the place's own check again;
once somebody signs, the window SHALL show `✓ Ready · branch X` (a clone: its target's note)
with `✓ Agents commit as <name> <<email>>.` and turn the start on. An author found SHALL count
only for the place it was found for.

#### Scenario: The author set in another tab
- **WHEN** the human sets LADO's author in Settings → Git servers and comes back to the window
  on `~/workspace/webapp`
- **THEN** the note gives way to `✓ Ready · branch main` and `✓ Agents commit as <name>
  <<email>>.`, and **Start in webapp** is on

#### Scenario: Another place after a found author
- **WHEN** an author was found for one place and the human picks another place nobody signs
- **THEN** the other place shows the note and the start is off

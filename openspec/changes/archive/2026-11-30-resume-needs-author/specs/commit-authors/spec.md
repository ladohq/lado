## REMOVED Requirements

### Requirement: A resume is not refused for its commit author

**Reason**: The human's decision (LAD-333, 30.11.2026): a resume the human asks for is
refused as a new session is, and LADO's own resume goes on with a warning.
**Migration**: Replaced by "A resume by hand starts only where somebody signs its commits"
and "LADO's own resume where nobody signs goes on and says so".

## ADDED Requirements

### Requirement: A resume by hand starts only where somebody signs its commits

A resume the human asks for, `lado start` of a stopped session without `--wait-for-login` and
`POST /api/sessions/{name}/resume`, SHALL be refused, before anything is stored, queued or
started, with the text and hint of "A new session starts only where somebody signs its
commits" when nobody signs its agents' commits by "The commit author follows one order"
(a session of a project: with the project's author); the session SHALL stay stopped.

#### Scenario: A stopped session nobody signs
- **WHEN** neither LADO nor git knows an author, the stopped session `webapp` is in
  `~/workspace/webapp`, whose own config has no `user.name`, and the human runs `lado start
  ~/workspace/webapp`
- **THEN** it exits 1 with `nobody signs the agents' commits: LADO has no commit author and
  git has no user.name or user.email` and the hint naming Settings → Git servers and `lado
  git-server author --name "Your Name" --email you@example.com`, and `webapp` stays stopped
  with no message queued

#### Scenario: The API refuses as the CLI does
- **WHEN** nobody signs at the folder of the stopped session `webapp` and `POST
  /api/sessions/webapp/resume` comes
- **THEN** it answers 400 with the same text, and `webapp` stays stopped

#### Scenario: An author from any layer
- **WHEN** the folder gets an author by LADO's author, by its own `git config
  user.name`/`user.email`, by a saved git server of its remote, or, for a session of the
  project `shop`, by the project's author
- **THEN** the session resumes as before, with no warning about its author

### Requirement: LADO's own resume where nobody signs goes on and says so

A resume LADO makes by itself, at the container's start and by `lado start
--wait-for-login` (`lado update`), SHALL NOT be refused because nobody signs its agents'
commits or git cannot read its config; it SHALL resume the session, add a warning with the
reason and the way to set an author to its output and loop.log, and queue LADO's message
about it for the supervisor before the human's first message.

#### Scenario: lado update resumes a session nobody signs
- **WHEN** nobody signs at the folder of the stopped session `webapp` and `lado start
  ~/workspace/webapp --name webapp --no-attach --wait-for-login` runs
- **THEN** it exits 0, the session runs, stderr has `lado: nobody signs the agents' commits:
  LADO has no commit author and git has no user.name or user.email; the session resumed, but
  its agents cannot commit: set the commit author in Settings → Git servers, or run: lado
  git-server author --name "Your Name" --email you@example.com, then stop and resume the
  session`, loop.log has the same line, and the supervisor's first messages include LADO's
  message `nobody signs the agents' commits` with that text, before the human's first message

#### Scenario: The container's start
- **WHEN** the container starts and resumes the marked session `webapp`, at whose folder
  nobody signs
- **THEN** the session runs, and after `lado: resumed session "webapp" at the container's
  start` its output has `lado: session "webapp": nobody signs the agents' commits: …`

#### Scenario: Somebody signs
- **WHEN** LADO's own resume finds an author at the session's folder
- **THEN** it adds no such warning and queues no such message

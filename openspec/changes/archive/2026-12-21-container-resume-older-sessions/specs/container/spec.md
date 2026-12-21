## ADDED Requirements

### Requirement: The container's start resumes no session started since it

The container's start SHALL resume a session not stopped whose tmux session is gone only
when its latest start (its creation or its latest `session_resume`) was before the UI
server's start; a session started or resumed since then SHALL be left to that start and
SHALL NOT be named in `docker logs`.

#### Scenario: A session started as the container starts
- **WHEN** a session is started right after the container's UI server starts, and the
  server's resume pass reads it after it is stored and before its tmux session exists
- **THEN** that start goes on alone: its supervisor gets to idle, the session has no
  `session_gone` event and no `session resumed` message, and `docker logs` does not name it

#### Scenario: A session of a killed container
- **WHEN** a session started before the container was killed is read by the next start's
  resume pass with its tmux session gone
- **THEN** it is resumed as before

### Requirement: A start under way in the server is no failed resume

A resume at the container's start refused because the server's process is starting or
resuming that session at that moment SHALL change nothing of it, SHALL NOT give up its
resume, and SHALL be said as `lado: session "<name>" runs already at the container's start`.

#### Scenario: The UI resumes the session the pass reaches
- **WHEN** the resume pass reaches a session whose resume from the UI is under way in the
  server's process
- **THEN** the session is neither stopped nor marked gone, the UI's resume ends with its
  supervisor running, and `docker logs` says
  `lado: session "<name>" runs already at the container's start`

## MODIFIED Requirements

### Requirement: The container's start resumes its sessions after the migration

When the UI server starts in a container, after `lado.db` is migrated (the CLI migrates
before the command, as before), it SHALL resume in the background, while it already
serves, one session at a time: each stopped session with `resume_at_start` set, and each
session not stopped whose tmux session is gone (the container ended without its stop:
`docker kill`, a crash, a tmux ended inside it) and last started before the server's
start. It SHALL NOT resume a session stopped without the mark.

#### Scenario: compose up after compose down
- **WHEN** after `docker compose down` with a running session the human runs `docker
  compose up -d`
- **THEN** the session runs again, its supervisor gets to idle, `docker logs` has the
  resumed line, `resume_at_start` is 0, and `lado doctor` warns about no agent config
  folder

#### Scenario: A container killed without SIGTERM
- **WHEN** a session runs and the container is ended with `docker kill`, then started
- **THEN** the session runs again with its supervisor idle and `lado doctor` warns about
  no agent config folder

#### Scenario: A new image on the home volume
- **WHEN** a container of a new LADO image starts on a home volume whose `lado.db` has the
  schema before and a session not stopped
- **THEN** `docker logs` has the upgrade line before the resumed line, `lado.db` has this
  LADO's schema and the session runs

#### Scenario: A session the human stopped stays stopped
- **WHEN** the container starts with a session stopped by `lado stop`
- **THEN** that session is still stopped and `docker logs` does not name it

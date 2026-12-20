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

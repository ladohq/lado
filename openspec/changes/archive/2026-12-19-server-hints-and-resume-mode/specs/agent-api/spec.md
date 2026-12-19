## ADDED Requirements

### Requirement: lado update resumes each session in the mode it recorded

`lado update` SHALL resume each session it stopped in the Agent API mode the session recorded, and a session that recorded none in the default mode, whatever its own process's mode. It SHALL bring the server back before the sessions when any of them recorded `server` mode. The command LADO prints to resume a session by hand SHALL name `LADO_AGENT_API=<mode>` when the recorded mode is not the printing process's.

#### Scenario: An update from a shell without the variable
- **WHEN** session `s` runs, started with `LADO_AGENT_API=server`, and the human runs
  `lado update` from a shell where `LADO_AGENT_API` is unset
- **THEN** the server comes back first, `s` resumes in `server` mode, and no `lado loop`
  runs for it

#### Scenario: An update from the UI
- **WHEN** `lado ui` started the server from a shell without the variable, session `s` runs
  in `server` mode, and the human starts the update from the UI
- **THEN** `s` resumes in `server` mode after the server is back

#### Scenario: Sessions of both modes
- **WHEN** session `a` runs in `server` mode, session `b` in the default mode, and the
  human runs `lado update` with `LADO_AGENT_API=server`
- **THEN** `a` resumes in `server` mode and `b` in the default mode with its `lado loop`

#### Scenario: A session that did not resume
- **WHEN** a `server`-mode session fails to resume during an update run without the
  variable
- **THEN** the line that tells how to resume it starts `LADO_AGENT_API=server lado start`

### Requirement: A server LADO's update starts is labelled so

A server that `lado update` starts, by its `lado ui` or by the `lado start` of a session it resumes, SHALL end its start line in `server.log` with `started by update`. The label SHALL reach no other process: not the server's environment, not an agent's.

#### Scenario: The UI server comes back
- **WHEN** the UI server ran and `lado update` brings it back
- **THEN** the new server's start line ends `, started by update`, not `, started by ui`

#### Scenario: The human's own lado ui
- **WHEN** no server runs and the human runs `lado ui`
- **THEN** the server's start line ends `, started by ui`

#### Scenario: A rollback to an earlier LADO
- **WHEN** an update rolls back to a LADO before this label and brings the server back
- **THEN** that server starts as before, labelled `ui`, and the rollback is not refused
  for the label

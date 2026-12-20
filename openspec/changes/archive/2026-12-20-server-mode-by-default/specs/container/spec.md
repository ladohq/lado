## MODIFIED Requirements

### Requirement: Outside a container the server's stop and start leave the sessions

When LADO does not run in a container, the UI server's end (`lado server stop`, SIGTERM,
Ctrl-C, `lado update`'s stop) SHALL change no session, and its start SHALL resume none.

#### Scenario: lado server stop on a machine
- **WHEN** a session of `inprocess` mode runs and `lado server stop` ends the UI server
  without `LADO_CONTAINER`
- **THEN** the session still runs, and a new `lado server` resumes nothing

## MODIFIED Requirements

### Requirement: In server mode the agent's side reads an artifact's file

In `server` mode the front of `lado mcp` SHALL resolve and check `write_artifact`'s `file`
by the same rule and with the same errors as `inprocess` mode, read it on the agent's
side and send its bytes with the call; `lado server` SHALL never open the file, and SHALL
check the resolved path by the same rule before it writes the artifact. The tool's
parameters SHALL be the same in both modes.

#### Scenario: A file of the worktree
- **WHEN** a `server`-mode worker calls `write_artifact(name="report",
  file="out/report.md")` and the file is in its worktree
- **THEN** the artifact is written with the file's bytes and media type, as in `inprocess`
  mode

#### Scenario: A file outside
- **WHEN** a `server`-mode worker passes `/etc/hosts`
- **THEN** the call fails with `inprocess` mode's error, and nothing of the file is sent
  to the server

#### Scenario: A file over the limit
- **WHEN** a `server`-mode worker passes a file of its worktree larger than an artifact
  may be
- **THEN** the call fails with `inprocess` mode's size error before the file is read

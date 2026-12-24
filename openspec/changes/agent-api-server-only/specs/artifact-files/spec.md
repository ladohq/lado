## RENAMED Requirements

- FROM: `### Requirement: In server mode the agent's side reads an artifact's file`
- TO: `### Requirement: The agent's side reads an artifact's file`

## MODIFIED Requirements

### Requirement: The agent's side reads an artifact's file

The front of `lado mcp` SHALL resolve and check `write_artifact`'s `file` by the rule of
the agent's worktree and `$TMPDIR`, with its errors, read it on the agent's side and send
its bytes with the call; `lado server` SHALL never open the file, and SHALL check the
resolved path by the same rule before it writes the artifact.

#### Scenario: A file of the worktree
- **WHEN** a worker calls `write_artifact(name="report", file="out/report.md")` and the
  file is in its worktree
- **THEN** the artifact is written with the file's bytes and media type

#### Scenario: A file outside
- **WHEN** a worker passes `/etc/hosts`
- **THEN** the call fails with the rule's error, and nothing of the file is sent
  to the server

#### Scenario: A file over the limit
- **WHEN** a worker passes a file of its worktree larger than an artifact may be
- **THEN** the call fails with the size error before the file is read

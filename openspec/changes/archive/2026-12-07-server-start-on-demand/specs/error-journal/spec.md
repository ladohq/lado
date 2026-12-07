## MODIFIED Requirements

### Requirement: LADO's refusals are not written to the journal

LADO's refusals that it prints as
reasons (the CLI's known errors, the errors `lado mcp` passes on to the agent) and
`state.SchemaError` SHALL NOT be written. One exception: the refusal of a server started in
the background (`lado server --started-by`), whose output nobody reads, SHALL be written as
`server:start`, but "a LADO server already runs", which is no failure.

#### Scenario: A refusal is no error
- **WHEN** `lado start` is refused because the folder is not a git repository
- **THEN** `errors.jsonl` gets no line

#### Scenario: A hook's server cannot start
- **WHEN** a hook starts the server and every UI port is busy
- **THEN** `errors.jsonl` gets one line with `where` `server:start` and the refusal

#### Scenario: A second server started at once
- **WHEN** a server started in the background finds another holding the lock
- **THEN** it exits 0, and `errors.jsonl` gets no line

## ADDED Requirements

### Requirement: A server that ended without stopping is written once

When LADO finds `server.json` with the server's lock free, a server that ended without its
own cleanup (killed, out of memory, crashed), it SHALL write one line `server:died` with
the pid, the version and the start time from that file before it removes the file.

#### Scenario: A killed server
- **WHEN** the server is killed with SIGKILL and the human then runs `lado doctor`
- **THEN** `errors.jsonl` has one line `server:died` naming its pid, and a second `lado
  doctor` adds none

#### Scenario: A server stopped by the human
- **WHEN** the server is stopped with `lado server stop` and the human runs `lado doctor`
- **THEN** `errors.jsonl` gets no line

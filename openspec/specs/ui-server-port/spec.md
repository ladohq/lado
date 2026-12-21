# ui-server-port Specification

## Purpose
How the UI server (`lado server`, `lado ui`) picks its port: 8000 or the
next free one up to 8020, or exactly `--port`, and what counts as a busy port.

## Requirements

### Requirement: A port busy at listen is a busy port

The UI server SHALL take a port as busy whether the kernel reports it at bind or at
listen: without `--port` it SHALL move on to the next port up to 8020, and with
`--port N` it SHALL fail with `port N is busy; leave out --port to take a free one`; it
SHALL NOT end with an uncaught `Address already in use`.

#### Scenario: Two servers start at the same moment
- **WHEN** a server starts without `--port`, binds port 8000, and another LADO server
  that bound the same port at the same moment starts listening on it first
- **THEN** it listens on a later port up to 8020 and starts

#### Scenario: An exact port busy at listen
- **WHEN** the same happens to a port asked for with `--port`
- **THEN** the server fails with `port N is busy; leave out --port to take a free one`

## ADDED Requirements

### Requirement: A session's passes keep one connection to the database

A session's passes SHALL use one connection to `lado.db` for as long as they run, in `lado
server` and in `lado loop` alike, and the server's keeper SHALL use one for its look; such a
connection SHALL be left between two calls in no transaction and with no read snapshot, and
SHALL be opened anew when `lado.db` is replaced, never writing through a deleted file.

#### Scenario: Passes without events
- **WHEN** a session's passes run 20 times while nothing happens in the session
- **THEN** they open at most one connection to `lado.db`

#### Scenario: Another process writes
- **WHEN** another process writes a message for an idle agent of the session between two
  passes
- **THEN** the next pass sees it and types it in, as before

#### Scenario: A checkpoint between passes
- **WHEN** another connection checkpoints `lado.db`'s write-ahead log between two passes
- **THEN** the checkpoint is not blocked by the passes' connection

#### Scenario: A pass fails inside a transaction
- **WHEN** a pass raises while its connection is in a transaction
- **THEN** the transaction is rolled back before the next call uses the connection

#### Scenario: The database replaced
- **WHEN** `lado.db` is deleted and made again while the passes run
- **THEN** the next call opens a new connection to the new file

#### Scenario: Another schema
- **WHEN** another process migrates `lado.db` to another schema while the passes run
- **THEN** the passes end on it as before, saying why in `loop.log`

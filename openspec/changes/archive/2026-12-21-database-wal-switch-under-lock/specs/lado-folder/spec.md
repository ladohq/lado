## ADDED Requirements

### Requirement: One process at a time makes lado.db and switches it to WAL

LADO SHALL switch `lado.db` to WAL mode only in a process that holds the lock under which it makes the database, so that two LADO processes opening a new `lado.db` at the same moment never switch it together; a process that finds `lado.db` not yet in WAL at this LADO's schema SHALL wait for that lock instead, and SHALL NOT retry a "disk I/O error".

#### Scenario: A second process comes while the database is made
- **WHEN** one process makes a new `lado.db` and holds the lock, the file there but not yet
  in WAL, and a second LADO process opens it
- **THEN** the second process waits for the lock without switching the database, and then
  opens it in WAL at this LADO's schema with no error

#### Scenario: An upgrade check meets a database being made
- **WHEN** `lado start` checks for a migration while another process makes a new `lado.db`
- **THEN** it switches nothing and migrates nothing

#### Scenario: A made database opens without the lock
- **WHEN** `lado.db` is in WAL at this LADO's schema and a LADO process opens it
- **THEN** it opens without taking the lock, as before

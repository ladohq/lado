## ADDED Requirements

### Requirement: A failure to open lado.db says SQLite's cause

When opening `lado.db` or making its tables fails, LADO SHALL raise SQLite's exception with its type and message unchanged and SHALL add notes naming SQLite's extended result name and code (or that this Python does not give it), the step that failed, how long a lock was retried, which of `lado.db`, `lado.db-wal` and `lado.db-shm` exist and their sizes, and the processes that have them open where the system tells it (Linux, macOS).

#### Scenario: A lado.db that is no database
- **WHEN** `lado.db` holds bytes that are no SQLite database and a LADO command opens it
- **THEN** it fails with `sqlite3.DatabaseError: file is not a database`, its notes name
  `SQLITE_NOTADB (26)` on Python 3.11+, the step, and `lado.db` with its size

#### Scenario: A lock held past the retries
- **WHEN** another connection keeps a new `lado.db` locked while LADO switches it to WAL,
  longer than its retries
- **THEN** it fails with `sqlite3.OperationalError: database is locked`, its notes name
  `SQLITE_BUSY` on Python 3.11+, the switch to WAL and the time retried, and on Linux and
  macOS the process that holds the other connection among those that have `lado.db` open

#### Scenario: The session loop still sees a lock
- **WHEN** a pass of the session loop meets that locked `lado.db`
- **THEN** it takes it as a short lock, as before the notes

#### Scenario: Python 3.10
- **WHEN** the open fails on Python 3.10
- **THEN** the note on SQLite's code says that this Python does not give it, and the other
  notes are as on Python 3.11+

#### Scenario: The open succeeds
- **WHEN** `lado.db` opens
- **THEN** no process list is read and nothing is written besides the database

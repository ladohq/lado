# lado-folder Specification

## Purpose
LADO's own folder, `LADO_HOME` (`~/.lado` by default): who may read it, how LADO makes it and
the files it keeps there, and what stays with the user's umask.

## Requirements

### Requirement: LADO makes its folder closed to other users

`state.home()` SHALL make a missing `LADO_HOME` with mode `700`, whatever the umask of the
process; its parents, when it makes them too, SHALL be made as before. Within
`home_not_made` it SHALL make nothing, as before.

#### Scenario: A first start
- **WHEN** a LADO process with umask `022` calls `state.home()` and `LADO_HOME` is not there
- **THEN** `LADO_HOME` is made with mode `700`

### Requirement: The start closes an open folder of the user's

`lado start` (every form) and `lado server` SHALL, first in their own work (after the
upgrade of lado.db every command makes), set `LADO_HOME` to mode `700` when its owner is the
process's user and its group or others have any permission, and print nothing about it. A `LADO_HOME` of another owner, or one already `700`, SHALL be left as it is. A
change of mode that fails SHALL be recorded in the error journal and SHALL NOT stop the
start; `lado doctor` names the open folder.

#### Scenario: An old open folder
- **WHEN** `LADO_HOME` is the user's at mode `755` and the human runs `lado start <folder>`
- **THEN** `LADO_HOME` is `700` afterwards and the output has no line about it

#### Scenario: The server closes it
- **WHEN** `LADO_HOME` is the user's at mode `750` and `lado server` starts
- **THEN** `LADO_HOME` is `700` and the server's output is as before

#### Scenario: Another owner's folder
- **WHEN** `LADO_HOME` belongs to another user and is `777`
- **THEN** `lado start` leaves its mode `777`

### Requirement: LADO's own files in its folder are 600

LADO SHALL make `lado.db`, `server.json` and its lock files in `LADO_HOME` (`server.lock`,
`update.lock`, `git-servers.lock`, `claude-config.lock`, `loop/<session>.lock`,
`telemetry/send.lock`) with mode `600`, whatever the umask and whichever LADO process makes
them; SQLite SHALL give `lado.db-wal` and `lado.db-shm` the database's mode. A file that is
there already SHALL keep its mode.

#### Scenario: A new database
- **WHEN** a LADO process with umask `022` opens `lado.db` for the first time
- **THEN** `lado.db`, `lado.db-wal` and `lado.db-shm` are `600`

#### Scenario: The server's files
- **WHEN** `lado server` starts with umask `022` on an empty `LADO_HOME`
- **THEN** `server.json` and `server.lock` are `600`

#### Scenario: An old database
- **WHEN** `lado.db` is there at `644` and `lado start` runs
- **THEN** `lado.db` stays `644`, behind the folder at `700`

### Requirement: The agents keep the user's umask

No LADO process SHALL change its umask: tmux, the agents it starts, and git in the human's
repositories SHALL make their files with the user's umask, as before.

#### Scenario: An agent's file
- **WHEN** an agent the server started under umask `022` makes a file in its folder
- **THEN** the file is `644`

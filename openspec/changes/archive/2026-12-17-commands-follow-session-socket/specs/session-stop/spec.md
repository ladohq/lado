## ADDED Requirements

### Requirement: lado update resumes a session on its recorded tmux socket

`lado update`, its resume after a failed install and its rollback SHALL resume each session on the tmux socket recorded with it, whatever the updater's `LADO_TMUX_SOCKET`; a session that recorded none SHALL resume on the updater's. Each command LADO prints to resume a session SHALL start with `LADO_TMUX_SOCKET=<socket> ` when that socket is not the printing shell's.

#### Scenario: Updated from another socket
- **WHEN** session `pay` runs on tmux socket `lado-a`, and `lado update` runs in a shell on
  socket `lado-b`
- **THEN** after the update `pay` runs on `lado-a`, its record still names `lado-a`, and
  `lado-b` has no tmux session `pay`

#### Scenario: Rolled back from another socket
- **WHEN** the update of the same `pay` from `lado-b` fails after the install and rolls
  back to the old version
- **THEN** `pay` runs on `lado-a` on the old version, and `lado-b` has no tmux session
  `pay`

#### Scenario: Updated in server mode
- **WHEN** the same update runs with `LADO_AGENT_API=server` and a LADO server running
- **THEN** `pay` runs on `lado-a` with `lado-a` in its record, exactly one LADO server runs
  after the update, and its passes find `pay` running

#### Scenario: A session that recorded no socket
- **WHEN** `lado update` from `lado-b` meets a running session whose record names no tmux
  socket
- **THEN** it resumes that session on `lado-b`, as before, and says in one line that such
  sessions are looked for on `lado-b` only

#### Scenario: A resume command names the socket
- **WHEN** the resume of `pay` from `lado-b` fails
- **THEN** the line and the update's result give `LADO_TMUX_SOCKET=lado-a lado start
  <repo> --name pay`; for a session on the shell's own socket the command is as before

### Requirement: lado attach attaches on the session's recorded tmux socket

`lado attach <session>` SHALL look for the session, attach to it and bring back its passes on the tmux socket recorded with it, whatever the shell's `LADO_TMUX_SOCKET`; a session that recorded none SHALL be looked for on the shell's. A session's `lado loop` SHALL run its passes on the session's recorded socket, whatever socket its own environment names.

#### Scenario: Attached from another socket
- **WHEN** session `pay` runs on tmux socket `lado-a`, and `lado attach pay` runs in a
  shell on socket `lado-b`
- **THEN** it attaches to `pay` on `lado-a` and does not say `No running session "pay"`

#### Scenario: Its loop brought back from another socket
- **WHEN** the default mode's `lado loop` of the same `pay` has ended, and `lado attach
  pay` runs in a shell on `lado-b`
- **THEN** a loop of `pay` runs again, its passes act on `lado-a`, and `pay` stays running

#### Scenario: Not running anywhere
- **WHEN** `lado attach pay` runs and `pay`'s tmux session is on neither socket
- **THEN** it says `No running session "pay" (see lado ls)` and exits 1, as before

### Requirement: lado start refuses a session running on another tmux socket

`lado start` of a session that is not stopped SHALL look for its tmux session on the socket recorded with it; when it runs there, the start SHALL be refused as "already running", naming that socket when it is not the shell's, and SHALL neither mark the session stopped nor start anything. A session that recorded no socket SHALL be looked for on the shell's.

#### Scenario: Started over from another socket
- **WHEN** session `pay` runs on tmux socket `lado-a`, and `lado start <repo> --name pay`
  runs in a shell on socket `lado-b`
- **THEN** it exits 1 with `session "pay" is already running (tmux socket lado-a); use lado
  attach pay`, `pay` is not marked stopped, its windows on `lado-a` still run, and
  `lado-b` has no tmux session `pay`

#### Scenario: Started over on its own socket
- **WHEN** the same start runs in a shell on `lado-a`
- **THEN** it is refused as before, with no socket named

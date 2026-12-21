# session-stop Specification

## Purpose
When a stop of a session is over: `lado stop`, `lado stop --all` and the UI's Stop return only
after the session's loop has ended, and the loop writes nothing into a LADO home that is gone.

## Requirements

### Requirement: A stop returns after the session's loop has ended

`lado stop <session>`, `lado stop --all` and the UI's Stop SHALL return only after the loop of
each session they stop (a `lado loop`, or a thread of `lado server`) has ended. Else, after
three loop intervals plus the database's lock wait (10 s; for `--all` once for all its
sessions), the session SHALL stay stopped and the stop SHALL fail with exit 1 and a line naming
the loop's lock and `loop.log` (with `--all` among the failures it names, after the other
sessions are stopped).

#### Scenario: The home deleted right after the stop
- **WHEN** session `s` runs, `lado stop s` returns, and LADO_HOME is deleted at once
- **THEN** after several loop intervals LADO_HOME, `lado.db` and `loop.log` do not exist

#### Scenario: Stop and start in a row
- **WHEN** `lado stop s && lado start s` runs on a running session `s`
- **THEN** `loop.log` says the first loop ended before the second started, and exactly one
  loop of `s` runs, the one started by the start

#### Scenario: A loop that does not end
- **WHEN** the lock `LADO_HOME/loop/s.lock` stays held after `lado stop s` marked `s` stopped
- **THEN** `lado stop s` exits 1 with `session "s" is stopped, but its loop did not end
  (LADO_HOME/loop/s.lock is held); see <LADO_HOME>/loop.log`, and `lado ls` shows `s` stopped

#### Scenario: A loop slowed down by a busy machine
- **WHEN** the loop of session `s` gets no CPU for longer than three loop intervals while
  `lado stop s` waits for it, and then goes on
- **THEN** `lado stop s` returns without an error once the loop has ended at its next pass

#### Scenario: A stop in server mode
- **WHEN** `lado stop s` runs on a `server`-mode session `s` whose passes run in the server
- **THEN** it returns after the server's thread of `s` has ended and let go of its lock,
  and the server goes on serving

### Requirement: The session loop writes nothing into a deleted home

The session loop SHALL end, writing nothing, when `LADO_HOME/lado.db` does not exist before a
pass; a `lado loop` process SHALL NOT make LADO_HOME, `lado.db` or `loop.log` again.

#### Scenario: The home deleted under a running loop
- **WHEN** LADO_HOME is deleted while the loop of session `s` runs
- **THEN** the loop ends at its next pass, and LADO_HOME does not exist afterwards

#### Scenario: The home deleted under the server
- **WHEN** LADO_HOME is deleted while the server runs the passes of session `s`
- **THEN** the server's thread of `s` ends at its next pass without a line in `loop.log`

### Requirement: lado ls and lado stop act on the session's recorded tmux socket

`lado ls`, `lado stop <session>` and `lado stop --all` SHALL look for and stop each session on the tmux socket recorded with it, whatever the shell's `LADO_TMUX_SOCKET`, and SHALL name that socket in the session's line when it is not the shell's; a session that recorded no socket SHALL be looked for on the shell's, and `lado stop --all` SHALL say so in one line when it met one.

#### Scenario: Listed from another socket
- **WHEN** session `pay` runs on tmux socket `lado-dev`, and `lado ls` runs in a shell on
  socket `lado`
- **THEN** `pay`'s line shows it running, with `(tmux socket lado-dev)`, and not `(tmux
  session is gone)`

#### Scenario: Stopped from another socket
- **WHEN** `lado stop --all` runs in a shell on socket `lado` while `pay` runs on
  `lado-dev`
- **THEN** `pay`'s tmux session on `lado-dev` is killed and the session is marked
  stopped, the output says `Stopped session "pay" (tmux socket lado-dev).`, and it has no
  line `Only sessions on tmux socket … are seen.`

#### Scenario: A session from before the record
- **WHEN** `lado stop --all` meets a running session whose record names no tmux socket
- **THEN** it looks for that session on the shell's socket, as before, and says in one
  line that sessions started before LADO recorded their tmux socket are looked for on
  that socket only

#### Scenario: The shell's own socket
- **WHEN** `lado ls` and `lado stop` run on the socket the session recorded
- **THEN** their lines are as before, with no socket named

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
- **WHEN** the `lado loop` of the same `pay`, started in `inprocess` mode, has ended, and
  `lado attach pay` runs in a shell on `lado-b`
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

# session-stop Specification

## Purpose
When a stop of a session is over: `lado stop`, `lado stop --all` and the UI's Stop return only
after the session's loop has ended, and the loop writes nothing into a LADO home that is gone.

## Requirements

### Requirement: A stop returns after the session's loop has ended

`lado stop <session>`, `lado stop --all` and the UI's Stop SHALL return only after the loop of
each session they stop (a `lado loop`, or a thread of `lado server`) has ended. Else, after
three loop intervals, the session SHALL stay stopped and the stop SHALL fail with
`session "<session>" is stopped, but its loop did not end (LADO_HOME/loop/<session>.lock is
held); see <LADO_HOME>/loop.log` (exit 1; with `--all` among the failures it names, after the
other sessions are stopped).

#### Scenario: The home deleted right after the stop
- **WHEN** session `s` runs, `lado stop s` returns, and LADO_HOME is deleted at once
- **THEN** after several loop intervals LADO_HOME, `lado.db` and `loop.log` do not exist

#### Scenario: Stop and start in a row
- **WHEN** `lado stop s && lado start s` runs on a running session `s`
- **THEN** `loop.log` says the first loop ended before the second started, and exactly one
  loop of `s` runs, the one started by the start

#### Scenario: A loop that does not end
- **WHEN** the lock `LADO_HOME/loop/s.lock` stays held after `lado stop s` marked `s` stopped
- **THEN** `lado stop s` exits 1 with the line naming the lock and `loop.log`, and `lado ls`
  shows `s` stopped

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

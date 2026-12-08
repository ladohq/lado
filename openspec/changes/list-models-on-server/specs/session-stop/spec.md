## ADDED Requirements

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

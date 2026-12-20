## MODIFIED Requirements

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

## Context

Four rough edges of `server` mode, and a measurement, before `server` becomes the default
(proposal). The human chose the hint by the case, each session's recorded mode at the
update, the label `started by update`, and measuring the cold start with no change of
code.

## Decisions

### D1. The hint is built where the lock is refused

`serve` builds the line when `take_lock` fails and `started_by` is None (a background
start still exits 0 without a word). Its parts:

- `a LADO server already runs at <url>` from `running()`, or without `at <url>` when no
  `server.json` is there yet (a server starting).
- The address part, with `server.json`: the address asked for is `address(host)` and the
  `--port` given. It is the same address when the host is the running one's and the port
  is not given or is the running one's. Then the line says `open it with lado ui`.
  Otherwise it says `to move it to <h>:<p> run lado ui --host <h> --port <p>`, where
  `<p>` is the port given, else the running one's. A host of the default 127.0.0.1 is
  still written out, so the command can be pasted as it is. In a container, where
  `lado ui` refuses another address (`_ui_restart`), it says `in a container its address
  is set by the container's .env` instead (found in review). Without `server.json` the
  address part is left out.
- The stop part, from `sessions_needing()`: with none, `to stop it: lado server stop`;
  with some, `it serves the running sessions <names>: to stop it anyway: lado server stop
  --force (their agents start it again at their next step)`.

One function makes the line, so the unit tests read every case without a process. Why
not `stop_by_hand`'s own text: that one is a refusal of a stop. This one is the answer to a
start, and it is the only one that knows the address asked for.

### D2. The start line first

`_serve` collects the start's warnings and notes (the problems of `LADO_PUBLIC_HOST`,
`listening.warning`, `listening.note`, the missing bundle) as it does now, but prints them
only after the start line. The start line itself stays where it is, after `server.json`
is written, so that whoever waits for the file finds it as before. The lines still go to
stderr, the start line to stdout. A background server sends both to `server.log` (one
open file, `O_APPEND`, both flushed), so the order there is the order of the calls.

### D3. The update gives each `lado start` the session's recorded mode

`_Update._resume` runs each session's `lado start` with
`LADO_AGENT_API=<sess.environment[MODE_VARIABLE] or inprocess>`, next to its tmux socket.
`inprocess` is written out, not left unset, so the updater's own value cannot leak in.
Every LADO version that reads the variable knows `inprocess`, and an older one ignores the
variable. `_server_first()` becomes a function of the stopped sessions: true when any of
them `passes_in_server`. The plan's line on the order uses the same function. The `lado ui`
that brings the server back keeps the updater's environment (proposal, Out of scope).

### D4. One rule for the printed resume command

`runtime.resume_command` puts `LADO_AGENT_API=<mode> ` before the command when the
session's recorded mode differs from `agent_client.mode()` of the printing process, as it
puts `LADO_TMUX_SOCKET=`. A session that recorded no mode gets no prefix. Every line that
prints it follows, from one place: the update's plan and its commands by hand, the
sessions an unfinished update left stopped, a session that did not resume, and the UI's
update dialog (`server/models.py`).

### D5. The label travels in a variable the update sets for its own commands

The update sets `LADO_STARTED_BY=update` in the environment of the `lado ui` and
`lado start` commands it runs (resume and rollback alike). Two places read it and use
`update` instead of their own label: `server/run.start_background` (`ui`) and
`server/run.ensure`'s caller in `runtime` (`cli:start`). Any other value is ignored. The
variable is kept from what LADO starts: `server_start.server_env` drops it, and the
agents' environment never takes it, since that environment is built from the login shell
and the launch, and a test checks that it is not there.

Why not a hidden option of `lado ui`: on a rollback the old version's `lado ui` would
refuse an option it does not know, and the rollback would fail on a label. A variable it
does not know is ignored, and its server says `ui` as now.

### D6. The cold start: measured only

Measured the same way on main and on the branch, on one disk, median of 10. First, the
time from the start of `lado server --started-by test` to its `server.json`. Second, the
time from a notification hook's start, with no server running, to the server's applying of
its event: live, or from the queue. The developer measures in LADO's container, the lead
on the slower Linux machine, the human on the Mac. The numbers go to the pull request and
to docs/design/agent-api.md, The numbers, measured. A branch slower than main by over
10 % stops the build for the human (the brief's threshold); nothing in this change
should move it.

### D7. Tests, by the lowest layer that catches each

| Requirement | Layer | Test |
|---|---|---|
| lado server over a running server says what works | unit | the line for each case of D1 (same address; other host; other port; host only; sessions; no `server.json`), with the lock held by the test; red on main for every case but none |
| lado server over a running server says what works | integration | `lado server` as a process over a running server with a `server`-mode session (fake agent): exit 1, the line, the same pid |
| A server's start line comes before its warnings | integration | `lado ui --host 0.0.0.0` over a loopback server: in `server.log` the new start line precedes `open to other machines`; red on main |
| lado update resumes each session in the mode it recorded | unit | `_resume` gives each `lado start` its recorded mode (server, default, none); `_server_first` from the sessions; `resume_command`'s prefix |
| lado update resumes each session in the mode it recorded | integration | `test_update_process`: an update run without the variable over a `server`-mode session and a default one: the server first, each session's recorded mode after, no `lado loop` for the `server` one; red on main |
| A server LADO's update starts is labelled so | unit | `start_background` and `ensure`'s label with and without the variable; `server_env` drops it |
| A server LADO's update starts is labelled so | integration | the update's resumed server's line in `server.log` ends `started by update`; red on main |

Negative tests are seen red on main first (the command and its output in the pull
request, or committed as `xfail(strict=True)` before the fix). The integration tests run
in both modes: `make test-integration` and `make test-integration AGENT_API=server`, the
isolation test green.

### D8. No live run

The hook's path, its budget and `lado mcp` do not change: only a refusal's text, the order
of two prints, the update's environment for its own commands and a label. The live run is
not needed; the lead decides.

## Risks

- A server-mode session resumed before the server, if `_server_first` missed it: the
  integration test of D7 checks the order.
- The label variable reaching a process it should not: the unit test of `server_env`, and
  a check that the agents' environment does not carry it.

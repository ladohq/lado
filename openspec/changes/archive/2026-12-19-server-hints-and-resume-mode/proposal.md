Task: LAD-411

## Why

Before `server` becomes LADO's default mode, every user will meet four rough edges of it
that so far only `LADO_AGENT_API=server` users met:

- `lado server` over a running server says "stop it with `lado server stop`". While
  sessions started in `server` mode run, that command refuses (server-stop), so the hint
  leads nowhere. What works is `lado ui --host/--port`, which moves the running server, or
  `lado server stop --force`.
- A server started on a non-loopback address writes its "listens on 0.0.0.0 …, open to
  other machines" warning to `server.log` before its own start line, so the warning reads
  as the previous server's. Root cause: `_serve` prints the start's warnings right after
  the bind, and the start line only after `server.json` is written.
- `lado update` resumes every session in the Agent API mode of its own process, not the
  mode the session recorded at its start. Root cause: the update runs `lado start` for
  each session with its own environment, and `lado start` takes the mode from its caller.
  From a shell without the variable, `server`-mode sessions come back in the default mode.
  From the UI, the update has the server's environment, and a server that `lado ui`
  started from such a shell does the same. The order is wrong too: the sessions then
  resume before the server.
- The server an update brings back is labelled `started by ui` in `server.log`, because
  the update starts it with `lado ui`; nothing tells it from the human's own `lado ui`.

The server's cold start on a slower Linux machine (about 2.04 s, against 0.7 s on a Mac
and in LADO's container) is past a notification hook's 2 s. The hook that started the
server then queues its event with the cause `starting`. The server applies it at that
launch's next request, or at its socket's next check, at most 2 s later, in order and
with no notice: this already is the spec's behaviour (agent-api, "A hook that finds the
server starting waits for it within its budget"). The human chose to measure it and record
the numbers, with no change of code.

Options weighed for the update's mode:

- A (taken, the human's choice): each session resumes in the mode it recorded, and the
  server comes first when any of them recorded `server`. Long-term cost: the update
  passes one more variable to each `lado start`. After the default flips, older sessions
  keep the default mode they ran in until the human starts them again.
- B: keep the updater's mode, documented. Long-term cost: none in code. The outcome would
  depend on the shell or the server the update ran from, and a session taken out of
  `server` mode would go back into it.

Options weighed for the hint:

- A (taken, the human's choice): a hint by the case. It says "open it with `lado ui`" for
  the same address, and gives the `lado ui --host … --port …` that moves the server for
  another one. Its stop part names `lado server stop`, or, while `server`-mode sessions
  run, those sessions and `lado server stop --force`.
- B: one fixed line naming every way. Cheaper, but it names `--force` to people who do not
  need it and leaves the address to fill in.

## What Changes

- **`lado server` over a running server points to what works.** It names
  `lado ui` for the same address, or the `lado ui --host <h> --port <p>` that moves the
  server for another one. To stop it, it names `lado server stop`, or, while `server`-mode
  sessions run, those sessions and `lado server stop --force`.
- **A server's start line comes first in `server.log`.** Its warnings and notes about the
  address, `LADO_PUBLIC_HOST` and the web UI's bundle follow it.
- **`lado update` resumes each session in the mode it recorded.** A session that recorded
  none, from an earlier LADO, resumes in the default mode. The server resumes before the
  sessions when any of them recorded `server` mode. The command LADO prints to resume a
  session by hand names `LADO_AGENT_API=<mode>` when the session's mode is not the
  printing process's, as it already names a foreign tmux socket.
- **A server an update starts is labelled `started by update`** in `server.log`, also a
  server that the update's resume of a `server`-mode session starts. A rollback to a LADO
  before this change labels it `ui`, as now.
- **The server's cold start is measured** on main and on the branch, on the slower Linux
  machine, on a Mac and in LADO's container, and the numbers go to
  `docs/design/agent-api.md`.
- CHANGELOG.md: the blank line inside 0.52.0's `### Fixed` goes; a line for each text
  users see.

## Out of scope

- `server` as the default mode, its documents, CI, a notice in the UI and the release:
  the next task of the epic, so that each part merges on its own.
- A faster cold start (lazy imports, loading the MCP SDK after the agents are taken): it
  moves the server's work. The human chose to measure only; a task of its own if the
  numbers call for it.
- A longer wait for a notification hook whose own server is starting: the spec forbids
  its budget to grow, and it would need a live run.
- The Agent API mode of the UI server the update brings back: it keeps the updater's
  environment, as now. The server records no mode of its own, and a UI update already
  passes the server's own environment on.
- A nested `connect()` under the kept connection, and `lado stop` failing in
  `terminal.close_viewers` while other sessions stay on the socket: later steps and
  BACKLOG.
- The flaky tests already in the tracker.

## Impact

- `src/lado/server/run.py` (the hint, the order of the start's lines),
  `src/lado/self_update.py` (the mode of each resume, the server's order, the label),
  `src/lado/runtime.py` (`resume_command`, the label of `ensure`), `src/lado/cli.py` or
  `server_start.py` (the label of `lado ui`'s start), `launch_env.py` if the label's
  variable must be kept from children.
- Docs: docs/cli.md (`lado server`, `lado update`, `server.log`'s labels),
  docs/design/agent-api.md (The numbers, measured), docs/design/modules.md where it
  describes these modules, CHANGELOG.md.
- Specs: server-stop, agent-api.
- No schema change, no MCP tool, no hook path change: no live run. A patch-level change
  of fixes; its lines go under 0.52.0 (unreleased).

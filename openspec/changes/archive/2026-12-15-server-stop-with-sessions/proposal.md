Task: LAD-406

## Why

In `server` mode (`LADO_AGENT_API=server`) the agents need `lado server`, and the commands
that stop it behave in ways the human cannot foresee while sessions run:

- `lado server stop` says "Stopped", and the next step of any agent starts the server
  again, on LADO's default address rather than where it ran. The command neither keeps it
  down nor says it will come back.
- The way the UI and `lado ui` tell the human to move the server to another address
  (`lado server stop && lado ui --host 0.0.0.0`, "stop it with `lado server stop` to start
  it on another host") races with the agents: between the two commands an agent's hook
  starts a server on the default address, and `lado ui --host 0.0.0.0` refuses it.
- While `lado update` or `lado uninstall` keeps the server down (it holds the server's
  lock), a hook that needs an answer tries the server for its full 10 s before it queues
  its event: about 20 s more per Claude Code turn (two such hooks).
- A server killed with `kill -9` leaves its Agent API socket
  (`/tmp/lado-<uid>/api-<h>.sock`) behind: the cleanup of its `server.json` does not touch
  it, and nothing else does, `lado uninstall` included.
- `server.log` gets a warning `shutdown error response for request 'listen:<n>' gave up:
  transport write blocked`, which looks like a fault of the server's stop.

Root causes:

- `cli.cmd_server` stops the server with no look at the sessions: nothing tells a session
  that needs the server (`runtime.passes_in_server`) from one that does not.
- `lado ui` restarts a running server only for another version (`keep_down`, then a start
  where it ran), never for another address, and it lets go of the lock before its own
  start, so a hook may start one in between.
- The client (`agent_client._attempts`) cannot tell a lock held by a starting server, which
  comes up within a second or two, from a lock that `lado update` or `lado uninstall` holds
  for minutes: it retries both for `RETRY_FOR`.
- The socket is removed only by the server's own exit (`Entry.close`). Whoever finds a dead
  server's `server.json` removes that file alone.
- The warning has nothing to do with the stop. `mcp_server.answer` answers a
  `subscriptions/listen` up to its acknowledgment, then cancels the SDK's session while it
  still holds that request; the SDK then tries to write a last error for it into a stream
  nobody reads any more, waits 1 s for that (`_SHUTDOWN_WRITE_TIMEOUT`) and logs the
  warning. Every listen costs 1 s of a server thread and one warning line (measured on
  `main`: 1.0 s per listen, one warning each; with the reading end closed first, 0.006 s
  and no warning).

Options weighed for `lado server stop` with sessions running (the human chose A):

- A (taken): refuse while running sessions need the server (started in `server` mode),
  naming them, `lado stop --all` and `--force`; the default mode and the container as
  before. Long-term cost: one look at `lado.db` per stop; the rule follows the session's
  own mode, so it stays right after `server` becomes the default.
- B: refuse whenever any session runs, in both modes. Rejected: in the default mode the
  server serves only the UI, so the refusal protects nothing, and the UI's hints that name
  `lado server stop` hit it.
- C: never refuse, warn. Rejected: the human still gets a server that comes back a moment
  after "Stopped".

Options weighed for moving the server to another address (the human chose to do it here):

- A (taken): `lado ui --host`/`--port` restarts a running server on the address it is
  given, as it already does for another version, and keeps hooks from starting one in
  between. The hints then need no `lado server stop`. Long-term cost: one restart path
  for version and address, shared.
- B: keep the hints and add `--force`. Rejected: the race stays.
- C: a separate task. Rejected by the human: `server` mode cannot become the default with
  this dead end.

Options weighed for a hook while the server is kept down (`design.md` D3):

- A (taken): the client queues at once when the server's lock and the update's lock are
  both held (only `lado update` and `lado uninstall` take the update's lock). Long-term
  cost: one more lock file the client looks at, read only, never made.
- B: a marker that `keep_down` writes. Rejected: `lado ui`'s short restart uses
  `keep_down` too, and there a hook should wait the second or two for the new server; a
  marker would also outlive a holder that died.
- C: no change, 10 s per hook. Rejected: about 20 s per Claude Code turn.

## What Changes

- **`lado server stop` refuses while sessions need the server**: when a running session was
  started in `server` mode it exits 1 naming those sessions, `lado stop --all` and
  `lado server stop --force`, and stops nothing. In the default mode, and for sessions that
  do not need the server, it stops it as before.
- **`lado server stop --force`** stops the server anyway and says which sessions will start
  it again at their agents' next step.
- **`lado ui --host`/`--port` moves a running server**: a server on another address is
  restarted on the one given (its port kept when only the host is given), saying so;
  hooks start no server in between. The container keeps its refusal.
- **The UI's hints** no longer name `lado server stop`: "Open LADO on another device"
  shows `lado ui --host 0.0.0.0`; the version banner after a reload says to run `lado ui`.
- **A hook does not wait while `lado update` or `lado uninstall` keeps the server down**:
  it queues its event at once; the front of `lado mcp` fails its call at once.
- **A dead server's socket goes**: whoever finds the server's lock free removes a socket
  left at the home's path, with a dead server's `server.json`; after `lado uninstall`
  neither the socket nor any queue folder of the home is left.
- **No `transport write blocked` warning and no 1 s per `subscriptions/listen`**.
- **What a stop waits for is written down**: open UI requests (1 s), the sessions' passes
  (up to 4 s) and the socket's watcher (up to 2 s); an Agent API request under way is not
  waited for: its client retries it on the next server under the same id, and it is
  processed once.
- **The orders of `lado update` and `lado uninstall` are pinned by tests in both modes**:
  update stops the sessions, then the server, installs, then starts the server and the
  sessions (`server` mode) or the sessions and the server (default mode); with no server
  running it holds the server's lock from its start. Uninstall keeps the server down
  first, then stops the sessions; it deletes the home, so nothing is gained by serving the
  sessions' last events.
- **Docs**: docs/cli.md (`lado server stop`, `lado ui`, the server in `server` mode),
  docs/design/ui.md (the server's lines, the banner, the dialog), docs/design/agent-api.md
  (the client while the server is kept down). CHANGELOG.md under 0.52.0.

## Out of scope

- `lado update`, `lado attach` and `lado start` from another tmux socket: a later change.
- The feed's "answered late" against "unreachable", a hook that started the server and
  queued its event, a long-lived `lado mcp` whose server died: LAD-398.
- The server's CPU at rest: LAD-400. `server` as the default mode: a later change.
- The `list_models` cache (LAD-399), unstable tests (LAD-401, LAD-382, LAD-384, LAD-393,
  LAD-405), Claude Code's deferred MCP tools (LAD-402).
- A stop that waits for the Agent API's requests under way: the client's retry under the
  same id already makes the result right (checked on both machines), and a wait would hold
  every stop, `lado update`'s too, for the longest call.
- A different order for `lado uninstall` (sessions first): the home is deleted, so serving
  the sessions' last events gains nothing, and holding the lock first keeps any start out.
- `lado server stop` keeping the server down: a server that sessions need and that never
  comes back would break them; `lado stop --all` is the way to stop everything.
- A system service (launchd, systemd) that owns the server: decided against in
  docs/design/agent-api.md.

## Impact

- Code: `src/lado/cli.py` (`lado server stop`, `--force`, `lado ui`'s restart),
  `src/lado/server/run.py` (the restart path, the socket's cleanup), `src/lado/server_start.py`
  (`kept_down`, the update lock's name), `src/lado/agent_client.py` (queue at once),
  `src/lado/self_update.py` (the lock's name from `server_start`), `src/lado/uninstall.py`
  (the socket after the stop), `src/lado/mcp_server.py` (`answer` of a listen),
  `web/src/Share.tsx`, `web/src/Shell.tsx`.
- Tests: unit, integration with the fake agent in both modes, vitest, live on four CLIs
  (the client's talk with the server changes), the manual checklist on Linux and macOS.
- Version: a CLI change (`--force`, a refusal, `lado ui`'s restart): the minor rule; the
  lines go under the unreleased 0.52.0, already a minor.

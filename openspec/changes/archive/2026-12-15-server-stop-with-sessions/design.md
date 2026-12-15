## Context

`lado server stop` (`cli.cmd_server`) calls `server_run.stop_starting()` and prints what it
stopped. `server_run.keep_down()` stops the server and returns its lock held; `lado update`
(`self_update._Update.run`), `lado uninstall` (`uninstall._Run._stop`) and `lado ui`'s
restart for another version (`cli.cmd_ui`) use it. A client (`agent_client._attempts`)
that finds nothing listening asks `server_start.start(who)`, which starts nothing while the
server's lock is held (`server_start.held`) or within the throttle (`server-start`), and
retries an event that needs an answer for `RETRY_FOR` (10 s). A dead server's
`server.json` is journaled and removed by `server_run.running()` and by `serve()`; its
socket stays. `self_update.lock_path()` is `LADO_HOME/update.lock`, held exclusively by
`lado update` and `lado uninstall` while they run.

## Decisions

### D1. Which sessions need the server, and the refusal

A session needs the server when it is not stopped (`stopped_at` unset) and
`runtime.passes_in_server(sess)` is true: the same rule that hands its passes to the server,
so there is one source of truth. `lado server stop` without `--force` reads
`state.list_sessions()` first; with such sessions it stops nothing and exits 1 with:

`lado: the LADO server serves the running sessions <a>, <b> (started with
LADO_AGENT_API=server): stop them first with lado stop --all, or stop the server anyway
with lado server stop --force; their agents start it again at their next step`

The order: `server_run.running()` first (it cleans up after a dead server, D5); when it
finds no server and the server's lock is free, the command says the server is not running,
as now, whatever sessions are recorded. Otherwise (a server runs, or one is starting: the
lock held) the sessions are checked before `stop_starting`, so a server still starting is
refused alike. A lock held by `lado update` or `lado uninstall` with sessions recorded is
refused alike too (they stop the sessions themselves; the human waits for them). A `lado.db` that cannot be read (a newer schema) is no refusal either:
the command stops as before and says nothing of sessions (the human's stop must not
depend on a database it cannot read). In the container sessions run in the default mode,
so its `lado server stop` keeps stopping the container.

### D2. `--force`

`lado server stop --force` stops as before (`stop_starting`); when sessions of D1 run it
adds a line to its output: `lado: the running sessions <a>, <b> start it again at their
agents' next step (stop them with lado stop --all)`. Exit 0. `--force` with no such
sessions behaves as without it.

### D3. A client queues at once while LADO keeps the server down

`server_start` gets `UPDATE_LOCK = "update.lock"` (`self_update.lock_path` builds its path
from it) and `kept_down(folder) -> bool`: true when the server's lock is held (`held`) and
`folder / UPDATE_LOCK` exists and an `LOCK_SH | LOCK_NB` on it fails. The file is opened
`O_RDONLY` without `O_CREAT` (a missing file or folder is "not kept down": a client never
makes a file in a home that `lado uninstall` deletes); the shared lock, when taken, is let
go at once.

In `agent_client._attempts`, an attempt that ends `NotListening` and finds `kept_down` for
its `LADO_HOME` raises `KeptDown(NoServer)` with `LADO keeps the server down (lado update or
lado uninstall runs)`: `NoServer` is not retried, so a hook queues its event at once and
the front of `lado mcp` fails its call at once. `_ask_for_server` is not called then. A
client without `LADO_HOME` never sees it (it starts nothing either). A hook's `hooks.log`
line ends as for any unreachable server: `unreachable: LADO keeps the server down (...);
queued`.

`lado ui`'s restart holds the server's lock without the update's, so hooks still retry
the second or two until its new server listens.

Cost on a normal call: none (the check runs only after `NotListening`).

### D4. `lado ui` moves a running server to the address it is given

In `cmd_ui`, a running server whose host (`server_run.address(args.host)` against
`info["host"]`) or port (`args.port` against `info["port"]`) differs is no longer an
error outside a container: it is restarted on `(args.host or info's host, args.port or
info's port)` by the path that restarts another version, factored into one helper
`server_run.restart(where) -> dict` used by both:

1. `held, _ = keep_down()`;
2. write `server-start` with the current time (`server_start` stamps it as `start` does)
   while the lock is held, so a hook that finds no server in the next 10 s is throttled
   and starts none;
3. `held.close()`, `start_background(*where)` (forced: it ignores the throttle),
   `wait_ready`;
4. the server that came up is on another address (another command's start): the
   existing refusal `came back at ... not on ...`, naming `lado server stop --force`.

It prints `lado: restarted the LADO server on <host>:<port> (it ran on <host>:<port>)`, or
for a version `lado: restarted the LADO server: <old> -> <new>` as now; both when both
differ. In a container the refusal stays (the container's address is set by its `.env`).
The errors that named `lado server stop` for a stop that failed name
`lado server stop --force`.

### D5. A dead server's socket goes with it

Whoever holds the server's lock with no server running removes a socket left at the
home's computed path, `agent_socket.socket_path(state.home(), os.getuid())`, when that path
is a socket (`S_ISSOCK` of `lstat`): `server_run.running()` under the lock it took (with
or without a `server.json`), `serve()` before it opens its own (it replaces it anyway), and
`lado uninstall` after `keep_down` (D6). The computed path, not `server.json`'s
`agent_api`: one rule for every caller, also when the file is gone or names another path.
A server opens its socket only while it holds the lock, so a socket found with the lock
free is always dead. Anything there that is not a socket is left alone.

### D6. `lado uninstall` keeps its order, and leaves no socket

The order stays: keep the server down, stop the sessions, wait for their loops and agents,
delete. After `keep_down` it removes the socket by D5; the queue folders live under
`LADO_HOME/agent-state/` and go with the home; a client after that finds no home and
makes nothing (`agent_queue.write` makes no folder, D3 opens no file). Integration tests
pin both, in both modes, also after a server killed with `kill -9`.

### D7. `lado update` keeps its order, pinned in both modes

As built: with a server, sessions are stopped, then the server (`keep_down`); without one,
`keep_down` comes first. The resume starts the server before the sessions in `server` mode
(`_server_first`) and after them in the default mode. The integration tests record the
order of these steps (the commands the fake installer's `lado` runs and the stops) in both
modes, and a session-end hook during the update queues at once (D3).

### D8. `subscriptions/listen` is answered without the 1 s

`mcp_server.answer` closes its reading end (`from_sdk.close()`) before it cancels the task
group. The SDK's last write for the cancelled listen then fails at once instead of waiting
1 s, and logs nothing at warning level. Measured: 1.0 s and one warning per listen on
`main`, 0.006 s and none with the change.

### D9. What a stop waits for

No change in code; written into the spec and docs/cli.md: a stop waits for open UI requests
up to `SHUTDOWN_GRACE` (1 s), the sessions' passes up to `KEEP_EVERY + KEEP_JOIN` (4 s) and
the socket's watcher up to `CHECK_EVERY` (2 s); an Agent API request under way is not
waited for. Its client retries it under the same id on the next server, which processes it
once (`Every hook event has an id and is processed exactly once`); a process it started (a
git of a fingerprint) ends by itself. The build measures a stop on Linux with a hook's
call under way and names which wait took the time.

### D10. Tests that are red on `main` first

- Unit `tests/test_server_run.py`: a socket at the home's path with the lock free is gone
  after `running()`.
- Unit `tests/test_cli.py` (or the file that tests `cmd_server`): `lado server stop` with a
  running `server`-mode session exits 1 naming it, and the server runs.
- Unit `tests/test_agent_client.py`: with both locks held by another process, a hook that
  needs an answer queues within 0.5 s and asks for no server.
- Unit `tests/test_mcp_server.py`: a listen is answered within 0.2 s and logs no warning.
- Unit `tests/test_server.py`: `lado ui --host 0.0.0.0` against a server on 127.0.0.1
  restarts it on 0.0.0.0 and its port.
- Integration `tests/integration/test_uninstall_process.py`: after a server killed with
  `kill -9` and `lado uninstall --yes`, no socket at the home's path.

The command and its red output go into the pull request, or a commit with
`xfail(strict=True)` comes first.

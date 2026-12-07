## Context

The code at `db3addc9` (main after the retype hold and the refused launch):

- `server/run.serve` takes `LADO_HOME/server.lock` (`take_lock(LOCK_WAIT)`), refuses with
  "a LADO server already runs" when another holds it, opens the Agent API's entry
  (`agent_socket.Entry.open`, its listener thread serving at once), reads the launches'
  queues, binds the UI's port (8000, then up to 8020), writes `server.json` and serves.
  Measured on Linux in LADO's container: from `Popen` to the socket accepting, 0.27–0.77 s
  (3 runs, the first cold).
- `server/run.start_background(host, port)` is `lado ui`'s start: it rotates `server.log`,
  then `Popen`s `lado server` with `os.environ`, output appended to `server.log`, in a new
  session. `wait_ready` waits for `server.json` and `/api/health`, 15 s.
- `server/run.running()` removes a `server.json` it finds with the lock free (a server that
  died) and says nothing.
- `loop.ensure(session)` starts a session's loop when its lock is free; `runtime.start_session`
  calls `loop.start` after the launch, `lado attach` and an already-running start call
  `loop.ensure`.
- The client (`agent_client`): `_request` connects to `LADO_AGENT_API_ADDRESS`; a connect's
  `FileNotFoundError` is "no socket at the address", `ConnectionRefusedError` "nothing
  listens at the address", both `Unreachable`; `_attempts` retries a call that needs an answer
  (0.1 s doubling to 1 s, for 10 s within the CLI's limit) and makes one attempt for a
  notification; what stays unreachable is queued (`_queue`). The front of `lado mcp`
  (`mcp_stdio`) retries for 10 s and exits with "LADO server is unreachable". The module
  imports the standard library, `agent_queue`, `error_lines`, `fingerprint` and
  `lado_home` only.
- An agent's environment (`runtime._launch_env`): the layers, then LADO's variables
  (`providers.base.agent_env`: `LADO_HOME`, `LADO_SESSION`, `LADO_AGENT`, the token,
  `LADO_TMUX_SOCKET`, `LADO_AGENT_API`, its address and queue, `LADO_ENV_DIR`, `LADO_REPOS`),
  the agent's own `TMPDIR`, git's and the provider's; their names in `LADO_LAUNCH_VARS`.
  `agent_env.without_launch` removes them; `agent_env` imports `lado.state`.
- `self_update` stops the sessions, then the server, installs, and resumes both;
  `uninstall._stop` stops the server first, then the sessions, whose agents may run their
  session-end hook after tmux kills them.
- `doctor.run_checks` is `lado doctor`'s alone (the UI's System panel uses `system_info`).
- The integration fixture starts a server per test in `server` mode; tests that need it down
  call `server_run.stop()` and `server_again()`.

## Goals / Non-Goals

Goals: in `server` mode the server is up whenever an agent or `lado start` needs it, started
by whoever needs it, for its own `LADO_HOME`, once, within its budget; `lado doctor` tells
the server's state in both modes; a dead server is journaled; LAD-373 is stable; the default
mode is unchanged but for doctor's `info` line.

Non-goals: the proposal's Out of scope (the default flip, `lado server stop` with running
sessions, the passes in the server, tool calls, agents without `LADO_HOME`, a system service,
the image's entry).

## Decisions

- **D1. Started on demand, by whoever needs it.** As the record's decision 2: `lado start`,
  `lado attach`, the hook's client and the front of `lado mcp`. Options: (a) **on demand**;
  (b) a system service; (c) `lado start` only. Reason: (a) needs nothing per OS, starts the
  caller's home's server, and keeps a server that died under a running session from staying
  down; (b) serves one home of the account; (c) leaves the hung messages of the proposal.

- **D2. One starter, light, shared.** A new module `lado.server_start` (the standard library
  and `lado.interpreter` only, so the hook's client may import it) holds the one way LADO
  starts a server in the background: the lock's probe, the throttle, the environment, the
  `Popen` (`interpreter.run_module("lado.cli", "server", ..., "--started-by", who)`, stdin
  from `/dev/null`, output appended to `server.log` (600), `PYTHONUNBUFFERED=1`, a new
  session, cwd `LADO_HOME`). `run.start_background` (`lado ui`) calls it with its host and
  port and keeps its `Started`; `agent_client` and `runtime` call it without. Options: (a)
  **a light module both sides import**; (b) the client spawns `lado server` itself and the
  CLI keeps `start_background`: two starters that can drift (one source of truth); (c) the
  client imports `server/run`: it loads `lado.state` and more into every hook, against the
  light entry (record, decision 9).

- **D3. When a client starts it.** In `_attempts`, at the first `Unreachable` that is "no
  socket at the address" or "nothing listens at the address" (not a timeout, not 503 "server
  stopping", not `NoServer`), the client asks the starter, which starts the server at most once per process
  (a module flag set by a start or a failed one: a hook's event and its `/hook/done` share
  it; an ask that started nothing leaves it to a later attempt). The hook of an agent's
  stop (SESSION_END: Claude Code's `SessionEnd`, OpenCode's and Kilo's `dispose`; its argv
  carries `--stop`) asks for none, so a `lado stop` while the server is down leaves no
  server behind (review H2, the human's option A); its event waits in the queue. Then it goes on as before: a call that needs an
  answer retries within its budget, which the start does not extend; a notification queues
  at once. The starter starts nothing when `LADO_HOME` is not in the environment, when that
  folder does not exist (it never makes it: an uninstalled home stays gone), when the
  server's lock is held (a server runs or is starting, or LADO keeps it down: D6), or within
  the throttle (D5). Options: (a) **at the first unreachable connect, once**; (b) before the
  first attempt, by `server.json`: a read per hook in the normal case, against the hook's
  time; (c) at each retry: many processes for one outage. Reason: (a) costs nothing while the
  server answers.

- **D4. The started server's environment.** The caller's environment without its launch's
  variables (`without_launch`, moved with its names to a light module both `agent_env` and
  the starter import) and without tmux's agent variables (`tmux.without_agent_vars`'s
  names), with LADO's settings the launch gave back on: `LADO_HOME`, `LADO_TMUX_SOCKET`,
  `LADO_AGENT_API`, `LADO_REPOS`, `LADO_ENV_DIR` (one list, beside `providers.base.agent_env`
  which sets them). So a server started by a hook gets neither the agent's token nor its
  config folders nor its `TMPDIR`, which is removed when the agent stops. Applied to every
  start, so a supervisor's `lado mcp` running `start_session` (its in-process backend) starts
  a clean server too; for `lado start` from a terminal it changes nothing. `LADO_TEST_ID` is
  kept: tests find their server. Options: (a) **the caller's without its launch**; (b) the
  user's login shell anew (`agent_env.resolve`): seconds in a hook; (c) as is: the agent's
  token and folders in the server. Reason: the server half takes what a launch needs from the
  session's record (record, decision 8); the server's own environment is only its settings.

- **D5. Two starters, a failing start.** The lock decides: a server started in the
  background (`--started-by`) that finds the lock held exits 0 without a line, and only a
  server holding the lock rotates `server.log` (moved from the starter, so a loser never
  rotates the winner's log). The starter writes `LADO_HOME/server-start` (600, its time) at
  each start and starts nothing while that is less than 10 s old (`agent_client.RETRY_FOR`):
  a server that cannot start (ports busy, a refused socket folder) is not tried by every
  hook. `lado start` ignores the throttle (a human waits for its answer). Options: (a) **the
  lock plus a 10 s stamp**; (b) the lock only: a doomed Python process per hook while the
  start fails; (c) a start lock held while the server comes up: more state for what the
  server's lock already decides.

- **D6. Keeping a server down.** A server whose lock is held cannot start, and the starter
  does not try. `lado update` holds the lock from the server's stop (from its own start when none
  runs) until it resumes;
  `lado uninstall` from the server's stop to its end; tests and the manual checklist keep a
  server down the same way (a fixture holding `server.lock`). Options: (a) **the lock**;
  (b) a variable that forbids starts: one more switch, and an agent launched before it
  would not see it; (c) stopping the sessions before the server in uninstall: a session-end
  hook may still run after its pane is killed (the uninstall spec's own scenario).

- **D6a. `lado server stop` during a start.** A server that holds the lock and has not
  written `server.json` yet is starting: `lado server stop` (`run.stop_starting`) waits
  for its file and stops it, and says "not running" only once the lock is free; a lock held
  without a server for `STOP_TIMEOUT` (an update, an uninstall) is a refusal that says so
  (review H1). Options: (a) **wait and stop it**; (b) say "starting" and stop nothing: the
  human runs it again; (c) as before: "not running", and the server stays.

- **D7. `lado start` and `lado attach`.** In `server` mode (LADO's own `LADO_AGENT_API`, as
  the launch reads it), `runtime.start_session` ensures the server before its first agent's
  launch: `run.running()` and `/api/health`, else a start (`--started-by cli:start`) and
  `wait_ready` (15 s); a server that does not come up refuses the start with its reason and
  `server.log`, before anything is made; started, `lado start` prints `lado: started the LADO
  server for the agents: <url> (pid <n>)`. The UI's start finds its own server. `lado attach`
  starts it without waiting, beside `loop.ensure`. Options for a failure: (a) **refuse**; (b)
  warn and launch: agents that cannot reach LADO. Reason: the human's answer (question
  #10471).

- **D8. `lado doctor`'s line.** `LADO server`, after `LADO's folder`: `run.running()` (no
  start, no write but the dead server's line, D9) and, when running, one request to the
  socket at `agent_socket.socket_path` (`GET /`, 2 s): any HTTP status line means it answers
  (the entry answers 404 before any state). In `server` mode `ok` / `FAIL`, in the default
  mode `info`; the texts are the proposal's and the spec's. Options: (a) **any answer on the
  socket**; (b) a health route on the Agent API: a protocol change for what a 404 tells;
  (c) `server.json` only: a socket a cleaner removed would look fine.

- **D9. The journal.** `run.running()` that finds `server.json` with the lock free writes one
  journal line `server:died` (`ServerDied`: the pid, the version and `started` from the file)
  before it removes the file, so once per dead server; a `lado server stop` or a signal the
  server handles leaves no file. A server started with `--started-by` whose start is refused
  (`LadoError` but "already runs", which exits quietly) writes `server:start` with the
  refusal: nobody reads its output. Exceptions stay journaled as today (`cli:server`).
  Options: (a) **the file left behind**; (b) a watchdog process: one more process per home.

- **D10. LAD-373.** The cause: the server applies a queued batch's events, then adds the
  notice (`_apply_folder` → `_notice`), and the test checks the notice as soon as the agent
  is idle. Shown red first by a delay before `_notice` (a test-only patch, not committed);
  the fix: the test waits for the notice, then asserts exactly one after a further check
  interval. Then 20 runs in a row in `server` mode. Options: (a) **the test waits**; (b) the
  notice in the first event's transaction: written before the batch is known.

- **D11. Tests that need a down server.** A fixture `server_down` stops the test's server
  and holds its lock until `server_again` (which releases it first) or the teardown;
  `test_server_outage.py`, `test_refused_launch.py` and the others that call
  `server_run.stop()` to keep it down move to it. A test of the start on demand stops the
  server and holds nothing. The teardown stops whatever server runs on the test's home, a
  started one included.

- **D12. `test_update_process.py` and `test_uninstall_process.py`** lose their pin to the
  default mode and run in both.

- **D13. The hold's end.** "The server holds back retyping after its own start" stays as it
  is: with the start on demand, a typed message's prompt-submit hook starts the server, and
  its receipt (live, or from the queue) ends the hold; the record's "keeps its typed
  messages sent" line is replaced by that.

## Risks / Trade-offs

- A hook that starts the server adds a fork and exec (milliseconds) to that hook only; the
  default mode's hook is unchanged (the mode is checked first). Measured before and after:
  the median of 20 hooks in each mode; over 10 % in the default mode stops the build.
- `lado server stop` while sessions run in `server` mode is undone by the next hook. Known,
  written in `docs/cli.md`, decided by a later change.
- A server started by an agent's hook runs with that agent's layers (its login shell's
  environment), not the human's terminal's: for one user they are the same shell; the
  session's own environment is taken from its record anyway.
- macOS: the server's `TMPDIR` after D4 is the layers' (the user's per-user folder), never
  the agent's; the socket is under `/tmp` whatever it is (record, decision 3).

# Stopping, moving and updating the server with sessions running: implementation plan

**Goal:** `lado server stop` refuses while `server`-mode sessions run (`--force` stops
anyway); `lado ui --host/--port` moves a running server; a client gives up at once while
`lado update` or `lado uninstall` keeps the server down; a dead server's socket goes; a
`subscriptions/listen` costs no 1 s and no warning; the update's and uninstall's orders are
pinned in both modes.

**Architecture:**
- `cli.py`: `server stop [--force]` with the sessions' check (D1, D2); `cmd_ui` restarts on
  another address through `server_run.restart` (D4).
- `server/run.py`: `restart(where)` shared by version and address (D4); `_remove_dead_socket()`
  called from `running()` and `serve()` under the lock (D5); `sessions_needing()` (D1).
- `server_start.py`: `UPDATE_LOCK`, `kept_down(folder)`, `stamp(folder)` (D3, D4).
- `agent_client.py`: `KeptDown(NoServer)` raised in `_attempts` (D3).
- `self_update.py`: `lock_path()` from `server_start.UPDATE_LOCK` (D3).
- `uninstall.py`: the socket removed after `keep_down` (D6).
- `mcp_server.py`: `from_sdk.close()` before the cancel in `answer` (D8).
- `web/src/Share.tsx`, `web/src/Shell.tsx`: the two strings (mock-up).

**Tech stack:** Python 3.10+ standard library; pytest with the fake agent, real tmux, git
and a real `lado server` (`--agent-api server`); vitest.

**Spec:** `openspec/changes/server-stop-with-sessions/` (proposal, design.md D1-D10, the
delta specs) and `docs/superpowers/specs/2026-12-15-server-stop-with-sessions-design.md`.

## Global Constraints

- The refusal's text: `lado: the LADO server serves the running sessions <a>, <b> (started
  with LADO_AGENT_API=server): stop them first with lado stop --all, or stop the server
  anyway with lado server stop --force; their agents start it again at their next step`.
- `--force`'s line: `lado: the running sessions <a>, <b> start it again at their agents'
  next step (stop them with lado stop --all)`.
- `lado ui`'s line: `lado: restarted the LADO server on <host>:<port> (it ran on
  <host>:<port>)`; the version line stays `lado: restarted the LADO server: <old> -> <new>`.
- The client's reason: `LADO keeps the server down (lado update or lado uninstall runs)`.
- The update's lock is opened `O_RDONLY`, never created by a client.
- Nothing names the epic's numbering, steps or `docs/epics/` in code, docs, specs or UI.
- Each red test is shown red on `main`'s code first (the command and output in the pull
  request, or an `xfail(strict=True)` commit first).
- Timings: `LC_ALL=C`, median of 20 successful calls; a hook or a simple call more than
  10 % slower than `main` stops the build to ask the human.

## Review Focus

- A `lado.db` of a newer schema at `lado server stop`: the stop goes on without the check
  (Task 1 test).
- A session whose tmux is gone but not marked stopped, `server` mode: it counts as running
  and refuses; `lado stop --all` clears it (Task 1 test).
- `lado ui --host <name of the same host>` (e.g. `localhost` for 127.0.0.1): no restart
  (`server_run.address` normalises it; Task 3 keeps `test_ui_with_a_name_of_the_running_servers_host_takes_it`).
- A regular file or a folder at the socket's path: left alone (Task 4 test).
- A client whose `LADO_HOME` was deleted by the uninstall: no `update.lock` made, no folder
  made (Task 2 test).

---

### Task 0: Timings and red tests on `main`

**Files:** the tests of Tasks 1-6 marked `xfail(strict=True)`, or their red output saved.

- [ ] **Step 1:** On `main`, Linux in LADO's container: median of 20 of a turn-end hook in
  `server` mode, of `list_agents`, and of a hook while a process holds both locks (expected
  about 10 s on `main`).
- [ ] **Step 2:** Write the red tests of D10 (listed in Tasks 1-6), run each with its node
  id, `-n0`, its marker for integration; record the red output.
- [ ] **Step 3:** Commit `Red tests for the server's stop with sessions running (LAD-406)`.

### Task 1: `lado server stop` and `--force`

**Files:**
- Modify: `src/lado/cli.py` (`cmd_server`, the `server` subparser: `--force`)
- Modify: `src/lado/server/run.py` (`sessions_needing() -> list[str]`)
- Test: `tests/test_server_run.py`; Create: `tests/integration/test_server_stop_sessions.py`

**Interfaces:** Produces `server_run.sessions_needing() -> list[str]`: names of sessions
not stopped with `runtime.passes_in_server`, `[]` when `lado.db` cannot be read
(`sqlite3.Error`, `state.SchemaTooNew` or what `state` raises for a newer schema).

- [ ] **Step 1: Failing unit tests** in `tests/test_server_run.py`:
  - a `lado.db` with a running session whose environment has `LADO_AGENT_API=server` and a
    tmux socket, a fake running server (as `test_server_stop_stops_a_server_still_starting`
    builds one): `cli.main(["server", "stop"])` exits 1, stderr has the refusal with the
    name, the fake server's pid still alive;
  - the same with `--force`: exit 0, the process ended, stdout `Stopped the LADO server at
    <url>.` and the `--force` line naming the session;
  - a running default-mode session: stopped, exit 0, no line about sessions;
  - no server and the lock free, a server-mode session recorded: `The LADO server is not
    running.`, exit 0;
  - a `lado.db` of a newer schema: stopped, exit 0.
- [ ] **Step 2:** Run `uv run pytest tests/test_server_run.py -n0 -k stop` — FAIL.
- [ ] **Step 3: Implement:**

```python
def sessions_needing() -> list[str]:
    """The sessions that need this server: not stopped, started in `server` mode
    (runtime.passes_in_server); none when lado.db cannot be read."""
    from lado import runtime

    try:
        return [
            s.name
            for s in state.list_sessions()
            if not s.stopped_at and runtime.passes_in_server(s)
        ]
    except (sqlite3.Error, LadoError):
        return []
```

  In `cmd_server`: `info = running()`; when `info is None and not _held()`: print not
  running, return 0. Else `names = sessions_needing()`; without `args.force` and with
  names: raise `LadoError(<refusal>)` (exit 1 by `main`). Then `stop_starting()` as now;
  with `args.force` and names, print the `--force` line to stderr.
- [ ] **Step 4:** Integration `tests/integration/test_server_stop_sessions.py`
  (`pytestmark = pytest.mark.integration`): with `--agent-api server`, a session of the fake
  agent; `lado server stop` exits 1 and `server.json`'s pid is alive; `lado server stop
  --force` ends it; the agent's next turn starts a server (`grep 'started lado server'
  hooks.log`). In the default mode (skip when `--agent-api server`): stop works, session
  runs.
- [ ] **Step 5:** Run `uv run pytest -m integration tests/integration/test_server_stop_sessions.py -n0`
  and with `--agent-api server` — PASS. Unit tests PASS.
- [ ] **Step 6:** Commit `lado server stop refuses while server-mode sessions run, --force stops anyway (LAD-406)`.

### Task 2: The client gives up at once while LADO keeps the server down

**Files:**
- Modify: `src/lado/server_start.py` (`UPDATE_LOCK`, `kept_down`)
- Modify: `src/lado/self_update.py` (`lock_path` from `server_start.UPDATE_LOCK`)
- Modify: `src/lado/agent_client.py` (`KeptDown`, `_attempts`)
- Test: `tests/test_server_start.py`, `tests/test_agent_client.py`

**Interfaces:** Produces `server_start.UPDATE_LOCK = "update.lock"`,
`server_start.kept_down(folder: Path) -> bool`, `agent_client.KeptDown(NoServer)`.

- [ ] **Step 1: Failing tests:**
  - `test_server_start.py`: a child process holding `server.lock` exclusively and
    `update.lock` exclusively → `kept_down` True; server lock alone → False; no
    `update.lock` file → False and no file made; a deleted home → False, nothing made.
  - `test_agent_client.py`: both locks held by a child, a hook of class needs-answer with no
    socket → returns within 0.5 s, the event in the queue, `hooks.log` names `LADO keeps the
    server down`, `server_start.start` not called (monkeypatched recorder); server lock alone
    held → retries (the existing retry test keeps passing).
- [ ] **Step 2:** Run them with `-n0` — FAIL.
- [ ] **Step 3: Implement:**

```python
UPDATE_LOCK = "update.lock"  # held by lado update and lado uninstall while they run


def kept_down(folder: Path) -> bool:
    """Whether LADO keeps the server of `folder` down: its lock held and the update's lock
    held too (lado update, lado uninstall). Opens no file it would make."""
    if not held(folder):
        return False
    try:
        fd = os.open(folder / UPDATE_LOCK, os.O_RDONLY)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        return True
    finally:
        os.close(fd)
    return False
```

  Note `held` opens `server.lock` with `O_CREAT`: call `kept_down` only where `held` is
  already called today (after `NotListening` with a home that is a folder: `home(env)`
  returns None for a missing one; check it first).
  In `agent_client._attempts`, on `NotListening` with `starter`: when the home of the
  environment is a folder and `server_start.kept_down(it)`, raise
  `KeptDown("LADO keeps the server down (lado update or lado uninstall runs)")` instead of
  asking; `KeptDown` subclasses `NoServer`, so nothing retries it.
- [ ] **Step 4:** Run the tests — PASS; `uv run pytest tests/test_agent_client.py tests/test_self_update.py -n auto` — PASS.
- [ ] **Step 5:** Measure a turn-end hook in `server` mode (median of 20) against Task 0.
- [ ] **Step 6:** Commit `A hook queues at once while lado update or lado uninstall keeps the server down (LAD-406)`.

### Task 3: `lado ui` moves a running server

**Files:**
- Modify: `src/lado/server/run.py` (`restart(where) -> dict`)
- Modify: `src/lado/server_start.py` (`stamp(folder)`, used by `start` and `restart`)
- Modify: `src/lado/cli.py` (`cmd_ui`)
- Test: `tests/test_server.py`, `tests/integration/test_server_stop_sessions.py`

**Interfaces:** Consumes `keep_down`, `start_background`, `wait_ready`. Produces
`server_run.restart(where: tuple[str, int]) -> dict` (the new server's `server.json`;
`LadoError` when it came back elsewhere) and `server_start.stamp(folder: Path) -> None`.

- [ ] **Step 1: Failing tests** in `tests/test_server.py`: replace
  `test_ui_with_another_port_than_the_running_servers_is_an_error` and
  `test_ui_with_another_host_than_the_running_servers_is_an_error` with: another port →
  restarted on it, same host, stderr line; another host → restarted there, its port kept;
  both host and version differ → both lines (replacing
  `test_ui_with_another_host_refuses_a_server_of_another_version_too` and the port twin); in
  a container → refused as before. A test that `server-start` is stamped before the lock
  is let go (record the order of `stamp` and `held.close`).
- [ ] **Step 2:** Run with `-n0 -k ui` — FAIL.
- [ ] **Step 3: Implement** `restart(where)`: `held, _ = keep_down()`;
  `server_start.stamp(state.home())`; `held.close()`;
  `info = wait_ready(start_background(*where))`; when `(info["host"], info["port"]) !=
  where`, raise the existing "came back at" error naming `lado server stop --force`. In
  `cmd_ui`: compute `want = (address(args.host) if args.host else info["host"], args.port or
  info["port"])`; outside a container, when `want` differs from the running one or the
  version differs, `restart(want)` and print the line(s); in a container keep the two
  refusals. Messages that named `lado server stop` for a failed stop name
  `lado server stop --force`.
- [ ] **Step 4:** Integration: with `--agent-api server`, a fake agent ending a turn in a
  loop while `lado ui --host 0.0.0.0 --no-open` runs; afterwards `server.json`'s host is
  `0.0.0.0` and each turn's end was processed once (`lado log`).
- [ ] **Step 5:** Run unit and integration — PASS.
- [ ] **Step 6:** Commit `lado ui moves a running server to the address it is given (LAD-406)`.

### Task 4: A dead server's socket goes

**Files:** Modify `src/lado/server/run.py` (`_remove_dead_socket`, `running`, `serve`);
Test `tests/test_server_run.py`.

- [ ] **Step 1: Failing tests:** a Unix socket bound and closed at
  `agent_socket.socket_path(home, uid, parent=<tmp>)` (the tests' parent), lock free:
  after `running()` it is gone; with a dead `server.json` too: both gone, `server:died`
  journaled once; a regular file and a folder at the path: left.
- [ ] **Step 2:** Run — FAIL.
- [ ] **Step 3: Implement:**

```python
def _remove_dead_socket() -> None:
    """Remove the Agent API's socket a dead server left at this home's path: only under
    the server's lock with no server running, and only a socket."""
    from lado.server import agent_socket

    path = agent_socket.socket_path(state.home(), os.getuid())
    with contextlib.suppress(OSError):
        if stat.S_ISSOCK(path.lstat().st_mode):
            path.unlink()
```

  Called in `running()` inside `with lock:` (always, not only with a `server.json`) and in
  `serve()` where it removes a dead `server.json`. If the tests' socket parent differs
  (look at how `tests/conftest.py` points `agent_socket.PARENT`), use that same parent.
- [ ] **Step 4:** Run — PASS. Commit `A dead server's Agent API socket goes with its server.json (LAD-406)`.

### Task 5: The uninstall and the update, pinned in both modes

**Files:** Modify `src/lado/uninstall.py` (`_stop`: `server_run._remove_dead_socket()`
after `keep_down`); Test `tests/integration/test_uninstall_process.py`,
`tests/integration/test_update_process.py`.

- [ ] **Step 1: Failing integration tests:**
  - uninstall: a session, the server killed with `kill -9` (`kill -0` first), `lado
    uninstall --yes`: no socket at the home's path, no home; in both modes.
  - uninstall in `server` mode: hooks of agents ending after the server's stop each end
    within 1 s (`hooks.log` times or the fake agent's record), no `agent-api-queue` folder
    and no `update.lock` under the home afterwards.
  - update: the order of steps recorded (the fake installer and the stops: session stopped,
    server stopped, install, then server and sessions in `server` mode / sessions and server
    in the default mode); a session-end hook during it queues within 1 s in `server` mode.
- [ ] **Step 2:** Run with `-m integration -n0`, both modes — the socket test FAIL on
  `main`; the queue folder test may pass on `main`: say so in the build report.
- [ ] **Step 3:** Implement the uninstall's line; nothing else in the order (D6, D7).
- [ ] **Step 4:** Run both files with `-m integration` in both modes — PASS.
- [ ] **Step 5:** Commit `lado uninstall leaves no socket of its home; the update's and uninstall's orders are tested (LAD-406)`.

### Task 6: The listen's answer

**Files:** Modify `src/lado/mcp_server.py` (`answer`); Test `tests/test_mcp_server.py`.

- [ ] **Step 1: Failing test:** `mcp_server.answer` of a 2026-07-28 `subscriptions/listen`
  returns the acknowledgment within 0.2 s, and `caplog` at WARNING has no record of
  `mcp.shared.jsonrpc_dispatcher`.
- [ ] **Step 2:** Run — FAIL (about 1.0 s, one warning).
- [ ] **Step 3:** `from_sdk.close()` right before `group.cancel_scope.cancel()`.
- [ ] **Step 4:** Run `tests/test_mcp_server.py tests/test_mcp_stdio.py -n auto` — PASS.
- [ ] **Step 5:** Commit `A listen is answered without a second's wait and a warning (LAD-406)`.

### Task 7: The UI's two strings

**Files:** Modify `web/src/Share.tsx` (`OPEN_COMMAND = "lado ui --host 0.0.0.0"`),
`web/src/Shell.tsx` (the banner after a reload: `run <code>lado ui</code>, which restarts the
server on its version.`); Test `web/src/Share.test.tsx`, `web/src/App.test.tsx`.

- [ ] **Step 1:** Change the tests' expected strings (the dialog's command; the banner's
  text and its commands `["lado ui"]`) — FAIL.
- [ ] **Step 2:** Change the two strings as in `mockup-server-commands.html` — PASS with
  `make web` (Node ≥ 22.22; else the vitest files alone and say so).
- [ ] **Step 3:** Screenshots of the dialog and the banner as run artifacts.
- [ ] **Step 4:** Commit `The UI's hints restart the server with lado ui (LAD-406)`.

### Task 8: Docs and CHANGELOG

**Files:** `docs/cli.md` (the `lado server stop` paragraph near "while sessions run in that
mode stops it until their next hook": the refusal, `--force`, what a stop waits for; `lado
ui`'s restart on an address), `docs/design/ui.md` (the server's lines at "`lado server
stop` ends it. A `lado ui --port N` ...", the banner, the dialog's command),
`docs/design/agent-api.md` (the client while LADO keeps the server down, the dead socket),
`docs/design/modules.md` (`server_start.kept_down`), the module docstrings, CHANGELOG.md
under `## 0.52.0 (unreleased)`:

- `### Improved`: **`lado server stop` no longer stops a server your sessions need.** With
  `LADO_AGENT_API=server` it names the running sessions and stops nothing; `lado stop --all`
  stops everything, `lado server stop --force` stops the server anyway.
- `### Improved`: **`lado ui --host` and `--port` move a running server.** It restarts on the
  address you give instead of asking for `lado server stop` first; "Open LADO on another
  device" shows `lado ui --host 0.0.0.0`.
- `### Fixed`: **No 20-second turns while LADO updates or uninstalls.** In `server` mode an
  agent's hooks no longer wait for a server LADO keeps down; a killed server's socket is
  removed, and `server.log` loses its "transport write blocked" warnings.

- [ ] **Step 1:** Write them; `make lint`; commit `Docs and CHANGELOG for the server's stop with sessions running (LAD-406)`.

### Task 9: End to end

- [ ] **Step 1:** `make lint`, `make test`; the changed integration files with
  `-m integration` in both modes; `openspec validate server-stop-with-sessions --strict`;
  the trial archive of `.lado/sdlc.md`'s Checks.
- [ ] **Step 2:** The timings of Task 0 again (median of 20): hook and simple call within
  10 % of `main`; an update with running sessions within 5 s of `main`.
- [ ] **Step 3:** Live: OpenRouter's balance first; `make test-live-local` on the four CLIs;
  Claude Code when the live token allows, else the reason; the cost to the supervisor.
- [ ] **Step 4:** The pull request's checklist (Linux bash and macOS zsh, real agents,
  isolated `LADO_HOME` and `LADO_TMUX_SOCKET`, `lado update`/`uninstall` only in a trial
  install): `lado server stop` with two server-mode sessions, refused and with `--force`;
  `lado ui --host 0.0.0.0` with sessions running; `lado update` with running sessions in
  `server` mode (turn time in seconds, no message typed twice); `lado uninstall` in a trial
  home (no socket, no queue folder); `kill -9` of the server then `lado server stop` (no
  socket); `server.log`'s lines at a stop (no "transport write blocked"); the default mode
  as before; `cat errors.jsonl` whole. Run by the developer on Linux in LADO's container
  before review.

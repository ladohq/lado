## 1. Timings and the red tests

- [x] 1.1 Timings on `main`, Linux in LADO's container, `LC_ALL=C`, successful calls only,
  median of 20: a turn-end hook and `list_agents` in `server` mode, and a hook while a
  process holds the server's and the update's locks. Check: the numbers in the build report.
- [x] 1.2 The red tests of D10 on `main`'s code. Check: the command and red output in the
  build report and the pull request, or `xfail(strict=True)` committed first.

## 2. The stop

- [x] 2.1 `lado server stop` refuses while `server`-mode sessions run, `--force` stops anyway
  and names them (D1, D2). Check: `tests/test_server_run.py` (refused, forced, default mode,
  no server, a newer `lado.db`), `tests/integration/test_server_stop_sessions.py` in both
  modes.

## 3. The client while the server is kept down

- [x] 3.1 `server_start.UPDATE_LOCK` and `kept_down`; `self_update.lock_path` from it; the
  client's `KeptDown` (D3). Check: `tests/test_server_start.py` (both locks, one lock, no
  file, no home: nothing made), `tests/test_agent_client.py` (queued within 0.5 s, no start
  asked; the server's lock alone still retried), the timing of 1.1 again.

## 4. lado ui on another address

- [x] 4.1 `server_run.restart(where)` for a version and an address, the throttle stamped
  before the lock is let go, `cmd_ui` restarting outside a container (D4). Check:
  `tests/test_server.py` (port, host, both with a version, container refused, stamp before
  let-go), `tests/integration/test_server_stop_sessions.py` (a hook during the restart,
  processed once, the new host in `server.json`).

## 5. The socket, the uninstall and the update

- [x] 5.1 A dead server's socket removed under the free lock by `running()` and `serve()`
  (D5). Check: `tests/test_server_run.py` (socket gone; regular file and folder left).
- [x] 5.2 `lado uninstall` removes the socket after `keep_down`; the orders of the update and
  the uninstall recorded (D6, D7). Check: `tests/integration/test_uninstall_process.py`
  (after `kill -9`; hooks within 1 s, no queue folder, no `update.lock`) and
  `tests/integration/test_update_process.py` (the order in each mode; a session-end hook
  queued within 1 s), both modes.

## 6. The listen

- [x] 6.1 `mcp_server.answer` closes its reading end before the cancel (D8). Check:
  `tests/test_mcp_server.py` (within 0.2 s, no warning), `tests/test_mcp_stdio.py`.

## 7. The UI

- [x] 7.1 "Open LADO on another device" shows `lado ui --host 0.0.0.0`; the version banner
  after a reload says to run `lado ui` (`mockup-server-commands.html`). Check:
  `web/src/Share.test.tsx`, `web/src/App.test.tsx`, `make web`; screenshots as run
  artifacts.

## 8. Docs

- [x] 8.1 docs/cli.md, docs/design/ui.md, docs/design/agent-api.md, docs/design/modules.md,
  the docstrings (what a stop waits for, D9), CHANGELOG.md under 0.52.0. Check: `make lint`;
  each doc true to the code.

## 9. End to end

- [x] 9.1 `make lint`, `make test`, the changed integration files with `-m integration` in
  both modes, `openspec validate server-stop-with-sessions --strict` and the trial archive.
  Check: commands and counts in the build report; CI green (`ci-ok`).
- [x] 9.2 Timings again: a hook and a simple call within 10 % of `main`, an update with
  running sessions within 5 s of `main`. Check: the build report.
- [x] 9.3 Live: `make test-live-local` on the four CLIs after OpenRouter's balance; Claude
  Code when the live token allows, otherwise the reason. Check: the build report, with the
  cost.
- [x] 9.4 The pull request's manual checklist (Linux bash, macOS zsh, real agents, trial
  `LADO_HOME` and `LADO_TMUX_SOCKET`), run by the developer on Linux in LADO's container
  before review. Check: the checklist in the pull request and its run in the build report.

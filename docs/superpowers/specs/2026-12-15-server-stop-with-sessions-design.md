# Stopping, moving and updating the server with sessions running: design

Task: LAD-406. Change: `openspec/changes/server-stop-with-sessions/`.

## What the user sees

In `server` mode (`LADO_AGENT_API=server`, opt-in):

- `lado server stop` while sessions started in that mode run stops nothing and exits 1:
  `lado: the LADO server serves the running sessions a, b (started with
  LADO_AGENT_API=server): stop them first with lado stop --all, or stop the server anyway
  with lado server stop --force; their agents start it again at their next step`.
- `lado server stop --force` stops it and says which sessions start it again.
- During `lado update` or `lado uninstall` an agent's turn no longer waits about 20 s for a
  server that LADO keeps down: its hooks queue their events at once.
- A server killed with `kill -9` leaves no socket behind once any LADO command looks for the
  server; after `lado uninstall` no socket and no queue folder of that home are left.
- `server.log` no longer gets `... gave up: transport write blocked`, and each agent's
  start no longer costs the server 1 s per `subscriptions/listen`.

In both modes:

- `lado ui --host 0.0.0.0` (or `--port N`) while the server runs on another address
  restarts it there and says so (`lado: restarted the LADO server on 0.0.0.0:8000 (it ran
  on 127.0.0.1:8000)`), instead of telling the human to run `lado server stop` first.
- The UI's "Open LADO on another device" shows the command `lado ui --host 0.0.0.0`; the
  banner for a page and a server of different versions, after a reload, says to run
  `lado ui` (mock-up `mockup-server-commands.html`).

The default mode is otherwise as before: `lado server stop` with default-mode sessions
stops the server and leaves them running. The container is as before.

## Root causes

See the proposal: the stop never looks at the sessions; `lado ui` restarts for a version,
not an address; the client cannot tell LADO's hold of the lock from a server starting; the
socket is removed only by the server's own exit; the warning comes from cancelling the
SDK's session while it holds a listen, not from the stop.

## Options and choice

The proposal weighs them: for the stop (refuse for server-mode sessions — the human's
choice; refuse always; warn only), for moving the server (`lado ui` restarts — the human's
choice; `--force` in the hints; a separate task) and for the client's wait (both locks —
taken; a marker of `keep_down`; no change).

## Decisions

Numbered in `design.md`: D1 which sessions need the server and the refusal, D2 `--force`,
D3 the client and the update's lock, D4 `lado ui`'s restart on an address, D5 the dead
server's socket, D6 the uninstall's order and socket, D7 the update's order, D8 the listen
answer, D9 what a stop waits for, D10 the red tests.

## Against the roadmap and the principles

- **The coming steps.** The rule of D1 follows each session's own mode, so it stays right
  when `server` becomes the default (the flip): every new session then needs the server and
  the refusal guards it. D4 removes the dead end the flip would otherwise ship in the UI.
  D3 keeps a turn short during the updates the flip makes common. The other tmux socket
  (a later step) and the feed's late answer (LAD-398) are untouched.
- **Neutral core.** Nothing here depends on a CLI: the refusal reads `lado.db`, the client
  rule sits in `agent_client` for every provider's hook and for `lado mcp`. The live run
  checks the four CLIs.
- **One source of truth.** "Needs the server" is `runtime.passes_in_server`; "LADO keeps it
  down" is the update's lock, already the one sign that an update or an uninstall runs;
  its file name moves into `server_start` and `self_update` builds its path from it; the
  socket's path is `agent_socket.socket_path`, computed, as the server computes it.
- **No silent drops.** The refusal names the sessions and both ways out; `--force` says
  who brings the server back; the client's `hooks.log` line says why it queued.
- **Only what is used.** One flag (`--force`), no new command; `lado ui` gains no option.

## Test layers

| Requirement | Lowest layer | Tests |
|---|---|---|
| lado server stop refuses while sessions need the server | unit (CLI on a `lado.db`, a fake server) + integration (real server, fake agent, `--agent-api server`) | `tests/test_server_run.py` or `tests/test_cli.py`; `tests/integration/test_server_stop_sessions.py` |
| lado server stop --force | unit + integration | same files |
| A stop does not wait for the Agent API's requests under way | integration (a hook's call cut by the stop) | `tests/integration/test_server_stop_sessions.py` |
| lado ui moves a running server | unit (`cmd_ui` with a fake server) + integration (a hook during the restart) | `tests/test_server.py`; `tests/integration/test_server_stop_sessions.py` |
| A hook that needs an answer retries... (modified) and A client gives up at once | unit (locks held by a child process) + integration (update and uninstall) | `tests/test_agent_client.py`, `tests/test_server_start.py`; `tests/integration/test_update_process.py`, `test_uninstall_process.py` |
| A dead server's socket goes with it | unit + integration (`kill -9`) | `tests/test_server_run.py`; `tests/integration/test_uninstall_process.py` |
| The uninstall leaves no socket and no queue | integration, both modes | `tests/integration/test_uninstall_process.py` |
| lado server stop stops a server still starting (modified) | unit | `tests/test_server_run.py` |
| Outside a container ... (modified) | unit, as now | the existing test, its session in the default mode |
| The dialog says how to publish LADO on loopback (modified) | vitest | `web/src/Share.test.tsx`, `web/src/App.test.tsx` (banner) |
| The listen answer (no requirement: a defect of timing and log) | unit | `tests/test_mcp_server.py` |

Integration tests run in both modes in CI (`make test-integration`, `AGENT_API=server`).
No UI e2e test: two strings change, no interaction; vitest pins them. No container test:
the container's behaviour does not change. Live: `make test-live-local` on the four CLIs,
since the client's talk with the server changes (D3), OpenRouter's balance checked first.

## Version

A CLI change (`--force`, a refusal, `lado ui`'s restart): the minor rule. CHANGELOG.md's
`## 0.52.0 (unreleased)` is already a minor: lines under `### Improved` (the stop, `--force`,
`lado ui`) and `### Fixed` (the turn during an update, the socket, the listen's warning).

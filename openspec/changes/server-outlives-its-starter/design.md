## Context

`server_start.start` is the one way LADO starts `lado server` in the background: for an
agent's hook and the front of `lado mcp` (`agent_client._ask_for_server`), for `lado start`
in `server` mode (`server/run.ensure`), `lado attach` (`cli.cmd_attach`, `loop.ensure`) and
`lado ui` (`server/run.start_background`). It returns `Started(process, log_from)`; callers
use `process.pid` (the `hooks.log` line) and `process.poll()` (`server/run.wait_ready`, to
refuse a server that ended as it started, and to wait for another server when the started
one exited 0 because it lost the lock).

The throttle: `start` writes `LADO_HOME/server-start` with its time and starts nothing
within `THROTTLE` (10 s) of it unless forced. Nothing removes the stamp.

## Decisions

### D1. A launcher between the starter and the server

`start` runs `interpreter.run_module("lado.server_start", <the server's argv>)` (a session
of its own, the server's environment and cwd, stdin the null device, stdout a pipe, stderr
`server.log`). Run as `__main__`, the module starts the argv it was given with
`subprocess.Popen(..., start_new_session=True)`, its stdout and stderr `server.log` (the
launcher's stderr), writes the server's pid as one line to its stdout and exits 0. The
starter reads that line (a bounded wait, 5 s, then OSError naming the launcher) and reaps
the launcher. The server is then a session leader whose parent has exited: the system
adopts it.

The server's argv still comes from `server_start.command` in the starter, so the
integration tests' fake server (`fake_provider.server_command`) and the unit tests' refused
command keep working. The launcher imports the standard library only (`server_start`
already does, with `interpreter` and `launch_env`).

Why: see proposal, options A to D. Cost per start: one Python start of a light module; the
threshold is 0.3 s over `main` (median of 20), measured in the build.

### D2. `Started` carries the server's pid

`Started(pid, log_from)` replaces `Started(process, log_from)`. `wait_ready` watches the
pid: gone (`_gone`, which already handles a process that is not this one's child) with the
lock held means the server lost the lock to another and the wait goes on for that one; gone
with the lock free is the refusal `the LADO server ended as it started: <last line of
server.log since log_from>; see <server.log>`. The exit code leaves the message: a detached
server's exit status reaches nobody. `_zombie` stays for a server an older LADO started.

### D3. The server ends the throttle once it is up

The server removes `LADO_HOME/server-start` once it holds the lock, listens on the Agent
API's socket, has written `server.json` and serves (uvicorn's startup done: `app.Server`
calls its `serving`, after the sessions' resume began), whoever started it; a server that
fails after `server.json` and before it serves keeps the stamp. `throttled()` is unchanged: no stamp, no throttle. A start that
fails, or a server killed before that point, leaves the stamp for its 10 s. A stamp removed
by a server that came up while another client had just written it costs at most one extra
start, which loses the lock and exits quietly.

Why: see proposal, throttle options A to C. This also fixes the front of `lado mcp` started
in the window, with no change to its at-most-once rule.

### D4. Tests that are red on `main` first

- Unit (`tests/test_server_start.py`): with the real launcher and a stand-in server command
  (a `sleep` of Python), the started pid's parent is not the test process and its pgid and
  sid are its own pid; red on `main` (the parent is the test process). A stamp removed by
  the server-side helper lets the next `start` go; a fresh stamp still throttles.
- Integration, fake agent, both modes where it applies: a server started by an agent's
  `lado mcp` survives the kill of that `lado mcp`'s process tree (kill by parent links, as a
  CLI would) and of its session's `lado stop`, another session's hook answered live, same
  pid in `server.json`; red on `main`. A server that came up and is killed 2 s after its
  start is started again by the next turn-end hook within 2 s of the kill (on `main` not
  before 10 s after the start); red on `main`.
- Smoke per CLI (Claude Code, Codex, Kilo, OpenCode): the server started by the agent
  (killed under the agent first, so that its hook or `lado mcp` starts the next) survives
  `lado stop` of that session. What the smoke cannot show (a long call of another session)
  goes to the manual checklist.

Each layer is the lowest that catches the bug: the parent link is a unit fact; the
survival of a CLI's stop crosses processes (integration with the fake agent, smoke with the
real CLIs, as only a real CLI ends its children its own way).

### D5. Version and docs

A fix: no CLI, MCP tool or schema change, the patch rule; the CHANGELOG line goes under the
unreleased 0.52.0, Fixed: stopping one session no longer stops the LADO server for the
others, and a server killed right after its start comes back within the agents' wait.
docs/design/agent-api.md (The start on demand: the launcher, the parent, the stamp's end),
docs/cli.md (the server in `server` mode: the throttle sentence), docs/design/modules.md
(`server_start`), the module docstrings of `server_start` and `agent_client`.

## Risks

- A CLI that adopts orphans itself (`PR_SET_CHILD_SUBREAPER` on Linux) would still be the
  server's parent: the manual check prints the parent for each CLI.
- The launcher's start counts against a hook's budget: it is waited for before the hook's
  attempts go on; measured in the build against the thresholds (a hook or simple call over
  `main` by more than 10 %, a start on demand by more than 0.3 s: ask the human).

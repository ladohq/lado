Task: LAD-403

## Why

In `server` mode a `lado server` that an agent's hook or `lado mcp` started on demand is a
child of that process, and it can end with it. In the manual check of the server's tool
calls on Linux (2026-12-10) the server that a Kilo agent's `lado mcp` had started ended by
a signal ("Shutting down" in `server.log`, no `server:died`) 3 s after `lado stop` of that
agent's session; a long call of another session then ended with "restarted during". One
session's stop must never cut the others: the server serves every session of its
`LADO_HOME`.

Root cause: `server_start.start` runs the server with `subprocess.Popen(...,
start_new_session=True)`. That gives it a session and process group of its own, so a
signal to the starter's group or a closed terminal does not reach it, but its parent is
still the starter: a CLI that ends its MCP server's whole process tree (by parent links)
takes the server with it, and every process the server runs for a call (a login shell,
git, tmux) has that `lado mcp` among its ancestors. The spec says so as an exception
(`start_session runs in the server on the calling session's record`, "its child until the
server is detached from its starter").

A second defect sits on the same path. The start on demand tries no start within 10 s of
the last one (`server_start.THROTTLE`, the stamp `LADO_HOME/server-start`), and a hook
that needs an answer, like the front of `lado mcp`, tries the server for 10 s
(`agent_client.RETRY_FOR`, `MCP_RETRY_FOR`). A server that came up and died within 10 s of
its start (a kill, a crash) is started again only when the throttle ends: with the fake
agent, a server killed 2.6 s after its start came back 7.9 s after the kill, and the hook
got its answer at 8.5 s of its 10 s; a cold start of 3.5 s (Linux, a fresh install) puts
the hook past its budget, its event queued and a "could not be reached" notice in the
feed; a `lado mcp` started in that window exits "LADO server is unreachable", its agent
without LADO's tools. Root cause: the throttle, meant for a server that cannot start, also
holds back the start after a server that started fine and then died.

Options weighed for the detachment (`design.md` D1):

- A (taken): a short-lived launcher between the starter and the server. The starter runs
  the light module `lado.server_start` as a process of its own (a session of its own);
  it starts the server in yet another session of its own, tells the starter the server's
  pid and exits at once, so the server's parent becomes the system's (pid 1, launchd on
  macOS, or the nearest process that adopts orphans). Long-term cost: one more Python
  start of a standard-library module per server start (tens of milliseconds), and the
  starter knows the server by its pid, not by a child process it can wait on.
- B: `os.fork` in the starter, `setsid` and a second start in the child. Rejected: the
  starter may be a `lado mcp` or a server with threads (a fork with threads is unsafe and
  deprecated from Python 3.12), and the fork copies the starter's memory.
- C: the server detaches itself (forks early in `lado server`). Rejected: every
  `lado server`, the human's in a terminal too, would change how it runs; the starter
  would wait for `lado.cli`'s import before it knew the pid.
- D: a system service (launchd, systemd) or a supervisor process. Rejected: out of the
  step's frame (a new process kind, an installer step per OS); decided against in
  docs/design/agent-api.md (decision 2).

Options weighed for the throttle (`design.md` D3):

- A (taken): a server that has come up removes the stamp. The throttle then holds only
  while a start has not come up yet, or failed before it did, which is what it is for;
  after a server that came up dies, the next client starts another at once. Long-term
  cost: a server that comes up and dies again and again is restarted by every client that
  finds it gone, not once in 10 s (each start still one at a time under the lock).
- B: a throttle shorter than the hook's budget less a cold start (5 s). Rejected: it
  still costs a hook up to 5 s after a death, a slower machine's start breaks it again,
  and a start that keeps failing is tried twice as often.
- C: the starter reads `server.json`'s pid and skips the throttle when that server is
  gone. Rejected: `server.json` stays after a kill and before the next start, so the
  starter would read a second state to tell "came up and died" from "never came up".

## What Changes

- **A server started on demand outlives its starter**: started by a hook, `lado mcp`,
  `lado start`, `lado attach` or `lado ui`, it is no process's child but the system's, in
  a session and process group of its own; ending the starter's process tree, or stopping
  the session whose agent started it, leaves it serving, the same pid in `server.json`.
- **None of a call's processes has an agent's process among its ancestors**: the
  exception for a server the supervisor's `lado mcp` started goes from the spec.
- **A server that came up and died is started again at once**: the throttle holds only a
  start that has not come up; a hook that needs an answer gets it within its budget after
  such a death, and a `lado mcp` started then gets LADO's tools.
- **`lado start` and `lado ui` still tell a server that ended as it started**: they watch
  its pid, and refuse with the last line of `server.log`; that line no longer names the
  server's exit code, which the starter of a detached server cannot see.
- **Docs**: docs/design/agent-api.md (The start on demand), docs/cli.md (the server in
  `server` mode), docs/design/modules.md (`server_start`), the module's docstring.
  BACKLOG.md loses its two throttle entries ("A server that dies within 10 s of its start
  comes back only after the throttle", "A `lado mcp` started within 10 s of a server's
  start that died exits unreachable"). CHANGELOG.md gets a line under 0.52.0, Fixed.

## Out of scope

- `lado server stop` while sessions run, the order of stop and start in `lado update` and
  `lado uninstall`, a hook's wait while the lock is held, the socket after `kill -9`,
  "transport write blocked": a later change about stopping and updating with sessions
  running.
- `lado update`, `lado attach` and `lado start` from another tmux socket: a later change.
- A hook that started the server and queued its event, and the feed's "answered late"
  against "unreachable": LAD-398.
- The server's CPU at rest: LAD-400. `server` as the default mode: a later change.
- The `list_models` cache (LAD-399), unstable tests (LAD-401), Claude Code's deferred MCP
  tools (LAD-402).
- A long-lived `lado mcp` that started a server which later died starts no second one
  (at most once per process, as specified): any agent's next hook starts it, and no
  report showed a call lost to it.
- The `lado loop` that `start_session` starts in the default mode stays a child of the
  supervisor's `lado mcp` (`start_new_session` only): the default mode keeps its process
  tree until the in-process path goes, and no CLI was seen to end it.
- A CLI that makes itself the adopter of orphans (Linux `PR_SET_CHILD_SUBREAPER`) would
  still adopt the server; none of the four is known to, and the manual check of each CLI
  shows the server's parent.

## Impact

- Code: `src/lado/server_start.py` (the launcher, `Started` by pid), `src/lado/server/run.py`
  (`wait_ready` by pid, the stamp removed once the server is up), `src/lado/agent_client.py`
  (its `started lado server (pid <n>)` line), callers of `Started.process`.
- Tests: unit (`tests/test_server_start.py`, `tests/test_server_ensure.py`), integration
  with the fake agent in both modes, the smoke per CLI, the manual checklist on Linux and
  macOS.
- Version: a fix, no CLI, MCP tool or schema change: the patch rule; the line goes under
  the unreleased 0.52.0.

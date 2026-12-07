# The server started on demand, and lado doctor's server line: design

Task: LAD-374, with LAD-373. Change: `openspec/changes/server-start-on-demand/` (its
proposal, the deltas of `agent-api`, `doctor`, `error-journal`, `test-processes` and
`uninstall`, and `design.md` with decisions D1–D13). This document puts them together for a
reader new to the work.

## 1. The problem

| What the human sees in `server` mode | Why |
|---|---|
| `lado start` launches agents that cannot reach LADO; `lado mcp` exits with "LADO server is unreachable" | nothing but `lado ui` starts `lado server` |
| A message typed while the server was down is neither confirmed, nor typed again, nor failed | the sweep rightly holds it while no server runs, and nobody starts one |
| `lado doctor` says nothing about the server | no check |
| A server killed or crashed leaves no trace | `run.running()` removes its `server.json` silently |
| `ci-ok` red about once in three pull requests (LAD-373) | the outage test reads the notice before the server wrote it |

## 2. What is built

```
who needs the server                    lado.server_start.start(who, force=False)
  lado start (server mode) ──force──►     LADO_HOME set and there?        no → nothing
  lado attach (server mode)  ────────►     server.lock free (probe)?       no → nothing
  hook client  ─ first "no socket" /      LADO_HOME/server-start < 10 s?  yes → nothing
  lado mcp front   "nothing listens" ─►     (unless force)
                 once per process          write server-start; Popen:
                                             lado server --started-by <who>
                                             env: caller's without its launch (D4)
                                             cwd LADO_HOME, out >> server.log, new session

lado server --started-by <who>
  lock held → exit 0, no line            (the loser of a race)
  lock taken → rotate server.log, start line "started by <who>", serve
  LadoError at start → journal server:start, exit 1

run.running(): server.json with the lock free → journal server:died once, remove the file
lado update / lado uninstall: hold server.lock from the server's stop, update from its start when none runs (D6)
lado doctor: LADO server — running? GET / on the socket answers within 2 s? (D8)
```

## 3. The flows

- **`lado start`, no server** (D7): before the first launch, `running()` and `/api/health`;
  none → a forced start, `wait_ready` 15 s, the line `lado: started the LADO server for the
  agents: <url> (pid <n>)`; then agents as before. A start that fails refuses `lado start`
  with the server's last line and `server.log`, nothing made.
- **A hook, the server stopped** (D3): the first attempt finds no socket → start → the
  retries (0.1 s doubling) reach the new server in about 1–1.5 s (the socket listens 0.3–0.8 s
  after the `Popen` on Linux) → the answer is printed as usual. A notification queues at
  once; the server reads the queue at its start.
- **A message typed while the server was down** (D13): the agent's prompt-submit hook is
  the one that starts the server; its receipt arrives live (or from the queue) and ends the
  sweep's hold.
- **Two hooks at once** (D5): both probe a free lock and start; one server takes the lock,
  the other exits 0 silently. The stamp keeps a third from trying within 10 s.
- **`lado update`**: sessions stopped, server stopped and its lock held, install, the lock
  released, resume (which starts the new server).

## 4. Why this way

- On demand, as the record's decision 2 and the session loop (`loop.ensure`) already do: no
  service per OS, the caller's own home (D1).
- One light starter for the CLI and the clients (D2): one source of truth, and the hook
  keeps its light imports.
- The lock is the one fact of "a server runs or must stay down" (D5, D6): no new variable,
  and tests and LADO's own stops use it alike.
- The clean environment (D4): the server is the home's, not an agent's; the server half
  takes each launch's environment from the session's record.

## 5. Neutral core and the roadmap

- Every provider's hooks go through `agent_client`; the start lives there and in the CLI,
  nothing above `providers/` knows a CLI. Kilo and OpenCode's plugin hooks run the same
  entry, so all four CLIs are covered; the live run checks them.
- The coming changes: the sessions' passes move into the server (a thread per session):
  the server is then up whenever a session runs, and this start is what brings it up. Tool
  calls over the socket reuse the front's start. Agents in containers (no `LADO_HOME`)
  start nothing, as the spec already says. When the server mode becomes the default, the
  default mode's doctor line becomes the check.

## 6. Tests by layer

| Rule | Layer |
|---|---|
| the starter's conditions, environment, stamp | unit (`tests/test_server_start.py`) |
| the client's one start, not on 503 or timeout | unit (`tests/test_agent_client.py`) |
| the quiet loser, the log's rotation, the journal lines | unit (`tests/test_server_runs.py`) |
| doctor's line in both modes | unit (`tests/test_doctor.py`) |
| update's and uninstall's held lock | unit, then integration (`test_update_process.py`, `test_uninstall_process.py`, both modes) |
| `lado start`, a hook, a hook without `LADO_HOME`, two hooks, the typed message | integration, fake agent, `server` mode (and both for the default's no-start) |
| LAD-373 | integration, 20 runs in `server` mode |
| the image's server answers on its socket | container |
| the four real CLIs with a stopped server | live run |

## 7. Questions settled with the human

Question #10471: the scale; the refusal of `lado start` when the server does not come up;
`lado start`'s line; doctor's texts; the two journal lines; `lado server stop` left to a
later change; the CHANGELOG line.

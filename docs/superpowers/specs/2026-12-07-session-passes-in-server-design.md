# The sessions' passes in lado server: design

Task: LAD-378. Change: `openspec/changes/session-passes-in-server/` (its proposal, the
deltas of `agent-api` and `session-stop`, and `design.md` with decisions D1–D13). This
document puts them together for a reader new to the work.

## 1. The problem

| What runs today in `server` mode | Why it must change |
|---|---|
| A `lado loop <session>` process per session, beside `lado server` | one process more per session; the process model decided a thread in the server (`docs/design/agent-api.md`, decision 4) |
| The supervisor's `start_session` tool starts a detached `lado loop` from the agent's process tree | no agent's process should start LADO's own processes |
| The pass's delays come from its process's environment at import | in the server they would be the environment of whoever started the server: nobody's session (decision 8) |
| The pass's tmux calls use the process's socket | in the server it is no session's; a missing socket reads as "the session is gone" |

The root cause: the pass is the body of a process (`loop.run`), not a job any LADO process
can run for one session.

## 2. What is built

```
lado server
  housekeeping ─┐
  agent_socket.watch
  keeper (every 1 s, woken by a start in this process)
     │  SELECT running sessions recorded LADO_AGENT_API=server with a tmux socket
     │  each without a live thread:
     └─► thread of session S
           take LADO_HOME/loop/S.lock (else end; the keeper looks again in 1 s)
           bind S's record: tmux socket, timings (tmux.using + runtime's bound timings)
           loop's pass body (shared with `lado loop`):
             why_stop → check_windows → check_starts → check_turns → sweep
             every S's interval, until a stop reason, tmux gone, another schema,
             a deleted home, or the server's stop event
           let go of the lock

lado start / resume (both modes)
  sessions.environment = {LADO_TMUX_SOCKET, LADO_AGENT_API, [timings set in the env]}
  default mode → loop.start (a `lado loop` process), as today
  server mode  → no process; the server's keeper takes it within 1 s

lado attach      default → loop.ensure ; server → server_start.start("cli:attach")
lado ls          server-mode session with its lock free → "the LADO server does not run
                 this session's passes ... run `lado attach S`"
```

The lock file stays the one rule: whoever holds `LADO_HOME/loop/<S>.lock` passes the
session, a `lado loop` process or the server's thread. `lado stop`, `lado update` and
`lado uninstall` keep waiting for it (`loop.wait_stopped`).

## 3. Options and the choice

| Question | Taken | Weighed | Why |
|---|---|---|---|
| Where the passes run (D1) | a thread per session in the server, under the lock file | the server starts `lado loop` processes; one thread for all sessions | the first keeps the process; the second lets one hung session stop all |
| How the server learns of a session (D3) | a look at the database every second | a request from the starting process; only at the server's start | one source of truth; covers every start, a `lado loop` that ends, a dead thread |
| Which sessions it takes (D4) | the mode recorded at the session's start | the server's own mode; the agents' queue folders | the agents' mode comes from the same start; the server's own mode is nobody's |
| An older session (D5) | keeps `lado loop` until its next start | a hand-over | no hand-over needed; `lado update` restarts every session |
| The timings (D6) | recorded per session when set, bound per thread and per hook | the server's environment; constants | holds whoever starts the server (a hook too) |
| A server that is down (D9) | started on demand, as today; `lado ls` names it | a watchdog in each `lado mcp` | the human's answer (#10744); a silent session loses no message |

## 4. Long-term fit

- **Roadmap.** The in-process path and `lado loop` go one minor release after the default
  flips (decision 5): then the pass body has one caller, the keeper, and `loop.py` keeps
  the body and its errors. Moving `start_session` into the server later needs nothing more
  here: the keeper already takes a session started anywhere.
- **Neutral core.** Nothing in the passes depends on a CLI; the four providers run the same
  passes as before, only in another process. The live run covers them.
- **One source of truth.** The database says which sessions run and in which mode; the lock
  says who passes one. No list of threads is kept anywhere else than the keeper's memory
  of its own live threads.
- **No silent drops.** A thread's crash is journaled and replaced; a stop that finds the
  lock held fails naming it, as today; `lado ls` says when a `server`-mode session has no
  passes.
- **Only what is used.** No new setting, option or route; the timing record exists for the
  tests, which set those variables today.

## 5. Tests by layer

| Requirement | Layer | Tests |
|---|---|---|
| Passes in the server, no `lado loop` | integration, both modes | `test_session_loop.py` (process helper by mode), the message and closed window test, the `start_session` test |
| The mode of the last start | unit + integration | `test_runtime.py` (the record); a resume in the default mode |
| Never two at once | integration | `lado loop` first, then the server; the server first, then `lado loop` |
| No session holds up another | integration (`server` mode) | A's pass hung in a tmux call; B's passes and hooks in time |
| The session's record | unit + integration | the bound timings; a server started by a hook keeps the short delays; two sockets |
| After a restart | integration | the server killed, a hook starts it, passes back, no message twice; `lado ls` unit test |
| The stop in server mode | integration | `lado stop` returns after the thread let go of the lock |

The negative tests run red on `main` first. A live run of the four CLIs follows, as this
change moves who types messages and notices a turn's end.

## 6. Version and changelog

No schema change, no MCP tool or CLI option change, no new dependency; the unreleased 0.51.0
already holds a minor. No CHANGELOG line: a user sees only one process fewer per session in
a mode that is still a switch.

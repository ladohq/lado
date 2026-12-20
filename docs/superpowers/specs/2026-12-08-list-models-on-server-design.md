# list_models on the server: design

Task: LAD-383. Change: `openspec/changes/list-models-on-server/`.

## What the user sees

In the default mode: `lado ls` and `lado stop` now find a session on the tmux socket it was
started on. From a shell with another `LADO_TMUX_SOCKET` (tests, manual checks, a second
LADO setup on one machine):

- `lado ls` shows such a session running, with `(tmux socket <name>)` in its line,
  instead of `(tmux session is gone)`;
- `lado stop <name>` and `lado stop --all` stop it on its own socket and say which one
  (`Stopped session "pay" (tmux socket lado-dev).`), instead of marking it stopped while
  its windows go on running; the line `Only sessions on tmux socket "…" are seen.` is gone.
  A session started by a LADO before the socket was recorded is looked for on the shell's
  socket, as before, and `lado stop --all` says so in one line when it meets one.

In `server` mode (`LADO_AGENT_API=server`, opt-in) the supervisor's `list_models` runs in
`lado server`: the same parameters and result; it no longer waits for the MCP SDK's cold
load in the supervisor's `lado mcp` (4.4 s on the human's Mac). It sees the agents'
environment of the session (its login shell, its outside folder `LADO_ENV_DIR`, LADO's and
the project's secrets), never the environment of the shell that started the server. A
session started by an earlier LADO and not restarted since gets "session "<name>" was
started by an earlier LADO and has no recorded environment for list_models; restart it:
lado stop <name>, then lado start". `lado update` restarts every running session, so it
meets this only after an upgrade by hand.

## Root cause

What a session's work needs of the environment (the agents' layers, the tmux socket) is
read from whichever process runs the code. In one process per agent that was the
session's own; in `lado server`, which serves every session of its `LADO_HOME`, and in a
shell with another tmux socket, it is somebody else's. The session records only its
socket, its mode and its timings, and the CLI commands do not read even the socket.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | record where each layer comes from (`LADO_AGENT_ENV`, `LADO_ENV_DIR`, `LADO_REPOS`, the login shell's starting variables), never a secret's value; resolve the layers from the record at each call; an `inherit` session sends its supervisor's environment with the call, kept nowhere | a few keys in the existing record; `inherit` leans on the supervisor's environment as today, decided again when agents run apart from the user's environment |
| B | record the whole starting environment, secrets included | the user's keys in plain text on disk for the session's life |
| C | keep `list_models` in the front until the agents' environment is not the user's | the SDK's cold load stays; `server` mode cannot become the default while a tool needs the agent's process tree |

Against AGENTS.md: **neutral core**: the record and the resolve know no CLI; the four
CLIs' lists run as in the default mode (Claude Code's built in, `opencode models`, `kilo
models`, `codex debug models`) and the live case checks each; **one source of truth**: the
record is the one place a session's environment sources live (the hooks' half, the passes
and now the tools read it), and `LADO_ENV_DIR`/`LADO_REPOS` of an `inherit` session come
from it, not from the sent environment; **no silent drops**: a missing record is refused
with the way out, never filled from the server; an unbound socket fails loudly instead of
reading as "gone"; **only what is used**: `LADO_REPOS` is recorded one change before its
reader, so the sessions do not need a second restart for the next tool (design D1);
**never touch the user's global config**: nothing new is written outside `lado.db`.
Against ROADMAP's coming stages: `finish_worker`, `spawn_worker`, `flow_start` and
`start_session` resolve the same layers through the same binding (`agent_env.acting_for`);
`spawn_worker` adds what only a launch needs; the agents' own environment without LADO's
variables (the stage after) does not change the record.

## How it works (server mode)

```
lado start ── records sessions.environment:
               LADO_TMUX_SOCKET, LADO_AGENT_API, timings (as before)
               LADO_AGENT_ENV, LADO_ENV_DIR?, LADO_REPOS?, HOME, USER, LOGNAME,
               SHELL, TMPDIR?, LANG?, SSH_AUTH_SOCK?   (no secret's value)

supervisor's CLI ─ tools/call list_models ─▶ front (lado mcp, no SDK)
     POST /mcp/call {request, initialize, environ: <the front's os.environ>}
                                   ─▶ lado server, a thread per connection
                                      token → agent; session_environment (socket, timings)
                                      agent_env.acting_for(record, environ, "list_models")
                                        no LADO_AGENT_ENV in the record → refusal
                                        shell:   $SHELL -ilc from the recorded base
                                        inherit: the sent environ, LADO_* from the record
                                      outside folder, LADO's and the project's secrets
                                        read now (as today)
                                      runtime.list_models → the CLIs' lists
     ◀─ {"message": <the SDK's answer>}   (nothing of environ kept or logged)
```

`lado ls`, `lado stop`: `runtime.on_its_socket(sess)` binds the recorded socket around
`session_status`, `stop_session` and the kill; the line names the socket when it is not
the shell's.

## Tests by requirement

| Requirement | Layer | Tests |
|---|---|---|
| The record (agent-api, "A session records…") | unit | `tests/test_runtime.py`: the keys recorded from a given environment, none of a secret layer's values, `LADO_AGENT_ENV` `shell` when unset |
| list_models in the server | unit | `tests/test_agent_env.py`: the layers from a bound record (shell base, outside folder, inherit with the record's `LADO_*`), nothing from `os.environ` under a binding; `tests/test_agent_client.py`, `tests/test_mcp_stdio.py`: `list_models` sent with `environ`, no SDK loaded; `tests/test_agent_socket.py`: the binding, `environ` in no row and in no journal line on a failure |
| list_models in the server | integration | `test_worker_model.py`, `test_session_model.py` both modes (`make test-integration` and `AGENT_API=server`); a new case in `test_mcp_tool_calls.py`: the server started with another `LADO_ENV_DIR` and `PATH`, the session's variable seen by the fake CLI's list; the front loaded no SDK and opened no `lado.db` |
| Isolation | integration | `test_mcp_tool_calls.py`: A's `list_models` held on a login shell that sleeps (`LADO_AGENT_ENV` unset, `SHELL` a script), B's `list_agents` and a hook answered in their usual bounds |
| No record → refusal | unit + integration | unit: the refusal's text, no CLI list run; integration: a session whose record lost the new keys (edited in `lado.db`) refused in `server` mode, answered after a restart; the default mode not refused |
| tmux checks and `NoSocket` | unit | `tests/test_tmux.py`, `tests/test_loop.py`: each check re-raises `NoSocket` |
| `lado ls`/`lado stop` on the recorded socket | unit + integration | unit `tests/test_cli.py`: the lines with and without a socket named; integration: a session on socket A, `lado ls` and `lado stop --all` from socket B (real tmux, fake agent) |
| Live | live | `tests/live/`: a `server`-mode `list_models` per CLI (Claude Code, Codex, Kilo, OpenCode), `make test-live-local` in LADO's container |

The negative tests go red on `main` first: the record and the server started elsewhere;
the refusal; no SDK and no `lado.db` in the front; `lado ls` and `lado stop --all` from
another socket.

## Measurements

`list_models` in `server` mode before and after, median of 20, on Linux in LADO's
container and on the human's Mac; the first call after the supervisor's start. The default
mode's hook and a simple call against `main` (over 10 % slower: stop and ask the human).

## Version and docs

A minor: `lado ls` and `lado stop` change what users see (CHANGELOG line under Changed).
No schema step. Docs: `docs/design/agent-api.md` (decision 8's status; "Not built yet"
without `list_models`; the record's keys), `docs/design/agents.md` (where the agents'
environment is resolved), `docs/design/modules.md` (`agent_env`, `runtime`,
`agent_client`), `docs/cli.md` (`lado ls`, `lado stop`).

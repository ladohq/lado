# The hook's server half on the launch's data: design

Task: LAD-370. Change: `openspec/changes/server-half-launch-data/` (its proposal, the deltas
of `agent-api`, `agent-token` and `provider-refusals`, and `design.md` with decisions
D1–D9). This document puts them together for a reader new to the work.

## 1. The problem

With `LADO_AGENT_API=server` a hook's server half runs in `lado server`, one process for
every session of a `LADO_HOME`. It still reads some of what it needs from its process's
environment, as it did when it always ran in the agent's hook. The server's environment is
no session's (`docs/design/agent-api.md`, decision 8), so in `server` mode:

| What the human sees | Where | Why |
|---|---|---|
| A model server's key, repeated in its refusal, in the chat, `lado.db` and the journal | `providers/base.without_keys` | reads `LADO_MODEL_KEY_*` from `os.environ` |
| Claude Code's 402 on a model server resumed again and again instead of told | `claude._refusal` | reads `LADO_MODEL_SERVER` from `os.environ` |
| A message typed on the server's tmux, not the session's | `tmux.socket()` | reads `LADO_TMUX_SOCKET` from `os.environ` |
| `lado mcp` or a hook served with another agent's token | `server/agent_socket` | the request names no agent to compare with the token |
| "500 internal error" in `hooks.log` after an upgrade under a running session | `agent_socket._hook_event` | `stored_request` raises `SchemaError` outside the server half's handler |

The default mode is right on all five and must stay as it is.

## 2. What is built

```
hook client (agent's env)                     lado server (thread per connection)
  POST /hook/event                              token verified
  Authorization: Bearer <token>                 Lado-Session/-Agent/-Instance == claims?  else 401
  Lado-Session/-Agent/-Instance  ───────────>   stored_request (SchemaError → hooks.log, null)
                                                agent_api.hook_event(in_server=True)
                                                  launch = HookLaunch(
                                                    server = provider.launched_on(agent),
                                                    keys   = kept keys of every model server)
                                                  with tmux.using(session.environment socket):
                                                    parse_event(native, payload, launch)
                                                    handle(...) ; after_commit: typing
```

In the agent's process (`inprocess`) the same `hook_event` builds `HookLaunch` from the
agent's own environment and binds no socket: nothing changes there.

The session's record, `sessions.environment` (schema 47), is a JSON object written at every
start and resume. Today it holds `LADO_TMUX_SOCKET`; S12's tools add the rest of the
session's environment to it.

## 3. Options and their long-term cost

**Where the server finds the launch's data.**

- Taken: the server reads what LADO recorded. The model server comes from the launch's
  files (`Provider.launched_on`), the keys from LADO's kept keys, the socket from the
  session's record. Cost: one schema step. The record is the one later tools extend.
- The client sends what its environment holds. A key would then travel in a request, and
  the client's word would decide where the server types.
- The server reads the agent's process environment. There is no `/proc` on macOS, and
  agents in containers (M2b) are out of reach.

**How the socket reaches tmux.** Taken: a context variable bound by the server's hook
(`tmux.using`). A `socket` argument through every typing path would change a dozen
signatures. One tmux server per `LADO_HOME` would break sessions kept apart by socket.

**Where the identity is checked.** Taken: three headers on every route, compared in the
entry with the token, where `hooks.log` and the journal are. A body field does not fit
`GET /mcp/tools`. A check in the client would never reach the server's journal.

## 4. Against AGENTS.md and the roadmap

- **Neutral core.** `HookLaunch` is in `providers/base`. Every provider takes it, and two
  use it: Claude (server, keys) and the OpenCode family (keys). The tmux and identity rules
  have no provider in them.
- **One source of truth.** The model server comes from the launch's files, as in the session
  loop (`runtime._server_keys`). The keys come from `model_settings`. The socket has one
  record per session, which S12 extends rather than adds a second.
- **No silent drops.** A session without a recorded socket gets a `hooks.log` line naming
  `lado stop`/`lado start`, and its message is typed later by the loop. An identity mismatch
  is logged and journaled. A schema error says why.
- **Only what is used.** The record holds one variable, the only one the hook's path needs
  now.
- **Roadmap.** M2a moves tools into the server. S11/S12 bind `tmux.using` and read
  `sessions.environment` in the same way. M2b removes LADO's variables from the agent, and
  this change already stops the server from relying on them.

## 5. Decided by the human (2026-12-04, "да всем")

1. The hook's identity check is in this step, along with `lado mcp`'s.
2. A hook's error in the server follows the server's choice of statistics, as `POST /errors`
   does.
3. A key changed in Settings under a running agent is not scrubbed in the server. This is
   accepted and documented, with no task.
4. A session without a recorded socket in `server` mode gets nothing typed by its hooks and
   one `hooks.log` line. The loop types the message about 75 s later.
5. OpenRouter does not repeat a key (checked 2026-12-04: `401 {"message":"User not
   found."}`). The manual check of "no key in the text" uses a local server that repeats
   it. The ordinary live run stays on OpenRouter.
6. No CHANGELOG line: server mode is an unreleased switch. Schema 47 rides in the unreleased
   0.51.0 minor.

## 6. Tests

Each requirement is tested at its lowest layer. The plan's tasks name the files.

- Providers with the context: unit tests.
- The record and its migration: `tests/test_state.py`.
- `tmux.using`: `tests/test_tmux.py`.
- The entry: `tests/test_agent_socket.py`.
- End to end with the fake agent and a real server, both modes:
  - the five tests pinned by LAD-357, unpinned;
  - a session on its own socket (new);
  - a hook with another agent's token (new).

Every negative test is red first in `server` mode.

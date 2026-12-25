# One interface for agents' processes: design

Task: LAD-438. Change: `openspec/changes/execution-backend/`.

## What the user sees

- Nothing, for a session on the UI server's own tmux socket (every ordinary install): the
  composer, answers to questions, the agent's terminal, gate popups, `lado attach`, start,
  stop, resume and finish behave as before, no slower.
- A session started on another `LADO_TMUX_SOCKET` than `lado server`'s (a developer's
  second LADO, the tests) is now reached by the UI: the human's message is typed into the
  agent, an answer to its question arrives, its terminal opens, follows the window's size
  and closes cleanly; its terminals' viewers are removed on its own socket when it stops.
  Before, those three routes looked on the server's socket and found no session.

Out: a second way to run agents (a container, later), paths as handles of a place, the
core's git behind an interface, any schema change, `LADO_TMUX_SOCKET` in the agent's
environment.

## Root cause

Which tmux server a call reaches is a context variable each caller must bind
(`runtime.session_environment`, `acting_for_session`, `on_its_socket`). The UI's composer
and answers routes do not bind it, and the terminal runs in a worker thread where no
binding reaches; they fall back to the server's own socket. The 132 tmux calls in 21
modules also leave no single place a second backend could implement.

## Options

| | What | Long-term cost |
|---|---|---|
| A | Bind the recorded socket in the three routes | Small now; the rule "each caller remembers" stays, the next route can forget, no seam for a second backend |
| B (taken) | `ExecutionBackend` in `lado/execution.py`; a backend object got per session from its record carries the socket; every call site goes through it | One module (~250 lines); every new agent verb added there once |
| C | A socket argument on every `tmux` function | The local backend's detail spreads through the core; every test fake changes signature |

B against ROADMAP.md: the next stages (session access, then an OS user or a container per
session) need exactly this seam, and the epic's test container backend implements it.
Against AGENTS.md: neutral core (no provider involved; the interface hides tmux from the
core, for every provider alike); one source of truth (the session's record names its
place; no second list); no silent drops (an ABC refuses a backend missing a verb; the
optional popup refuses by name and is journalled); only what is used (the verbs of today's
calls, no more; the host's own login windows and teardown stay functions).

## The interface

Verbs, each on the session's recorded socket (`for_session`) or this process's
(`local()`): `start_host`, `launch`, `alive`, `agents`, `kill`, `kill_session`,
`type_text`, `open_terminal` (a `Viewer`: name, attach argv, size), `terminal_size`,
`close_terminal`, `close_viewers`, `popup` (optional), `attach_command`, and the attribute
`socket`. The local implementation calls today's `tmux.<function>` by attribute inside
`tmux.using(socket)` when it holds one, so `fake_tmux` and every test that replaces a
`tmux` function keep working, and a session without a recorded socket acts exactly as
before. Detail: `design.md` D1-D8.

## Where it sits

```
runtime · runs · terminal · logins · cli · uninstall · loop · agent_api · server/*
                │  verbs (for_session / local)      │ host functions, neutral names
                ▼                                   ▼
                     lado/execution.py  (ExecutionBackend, LocalBackend)
                                        │
                              lado/tmux.py   ·   lado/gui_session.py
```

`doctor.py` keeps three names of `tmux` for its check of the installed tmux (allow-listed).

## Tests

| Rule | Layer | Test |
|---|---|---|
| One interface; nobody else imports `lado.tmux` | unit | `tests/test_execution_imports.py` (ast, allow-list) |
| A backend binds its socket per verb, also in another thread; none recorded acts as today; a backend missing a verb cannot be made; popup refused by name | unit | `tests/test_execution.py` |
| The popup's refusal keeps the gate and journals a line | unit | `tests/test_runs.py` (a backend without popup) |
| The UI's composer, answers and terminal reach a session on another socket; its viewers are removed there at stop | integration (real tmux, fake agent, real `lado server`) | `tests/integration/test_session_sockets.py`, red on `main` first |
| Nothing else changes | the whole suite | unit, integration, UI, smoke (CI), no test changed for behaviour |

Manual check (in the pull request from the start): Linux (`lado-check`, a checker agent)
first, then the Mac (the human's Claude Code session).

## Thresholds

The longest integration shard at most `main` + 5 % (median of three runs each); the UI
terminal's open and a delivery at most +20 % against `main` on Linux and the Mac; past
~600 added non-test lines, ask the human whether to split.

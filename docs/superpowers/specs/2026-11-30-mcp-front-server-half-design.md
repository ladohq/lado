# The lado mcp front as a client of the server half: design

Task: LAD-332. Change: `openspec/changes/mcp-front-server-half/` (its proposal, the delta of
the new capability `mcp-front-halves`, and `design.md` with decisions D1–D13). This document
puts them together for a reader new to the work.

## 1. The problem

Each agent's LADO MCP server, `lado mcp` (`python -m lado.mcp_stdio`), is one process:

- a fast front that answers the first requests from a cache;
- the MCP SDK behind two pipes.

The front reads and writes `lado.db` itself: the agent's row for its tool set, and the
launch's `mcp_ready`. It also checks the agent token itself. LADO's Agent API moves the
state behind one server, and `lado mcp` becomes its client, as `lado hook` did in the
previous change (`agent_client`, `agent_api`). Today the front module imports `lado.state`
at its top and is wired to the SDK by hand, so there is no line along which a transport
could later cut it.

**Root cause.** The front was written for a fast start, as one process that owns
everything. Its two reads of state went straight to `lado.state`.

## 2. What is built

```
CLI ──stdio──> python -m lado.mcp_stdio            (env: LADO_SESSION, LADO_AGENT, LADO_INSTANCE, LADO_AGENT_TOKEN)
                 │
                 │  front: mcp_stdio (no lado.state / runtime / tmux at import)
                 │    main: agent_client.mcp_refusal(token, call) ── refused → exit, as today
                 │    reader: _prepare → agent_client.mcp_tool_set(token, call) → cache key → cached answers
                 │            first cached tools/list → agent_client.mcp_ready(token, call)
                 │    backend = InThreadBackend(load): load(); open(token, call, record_ready) → McpStream
                 │    feed: queue → stream.send_line     writer: stream.recv_line → client
                 │    main thread: stream.run()          (the SDK serves, as today)
                 │
                 ├─ in the same process ─> server half: agent_api
                 │      agent_token.refusal("mcp", …) before any read; get_agent → tool_set; add_event(MCP_READY)
                 │
                 └─ in the same process ─> MCP SDK: mcp_server.build / serve (unchanged)
```

Nothing that an agent or the user sees changes:

- the tools, the answers and the texts;
- the refusal's line;
- `hooks.log` and the error journal;
- the cache and its folder;
- the argv and environment in each provider's config.

## 3. Options weighed

| Option | Long-term cost |
|---|---|
| A (taken): the front calls three functions of `agent_client`, served by `agent_api`; the SDK sits behind `McpBackend` | three short calls on each side and a backend class; the transport replaces the calls' bodies and adds a backend, the front stays |
| B: a separate client and server pair for `lado mcp` | two server halves, two token checks to keep in step, the transport built twice |
| C: lazy `import lado.state` inside the front | passes the import test while the front still owns state; the next stage rewrites it |

Held against the principles (AGENTS.md):

- **Neutral core.** Nothing here knows a provider. The four CLIs start the same `lado
  mcp`, with the same config as before.
- **One source of truth.**
  - The token is checked in one place, `agent_token.refusal`, now called by the server
    half for `lado mcp` as for the hook.
  - The tool set's rule is `mcp_stdio.tool_set`, used by both the server half and
    `mcp_server.build`.
  - Where `LADO_HOME` is lives once, in `lado_home.path()`, which `state.home_path` returns.
- **No silent drops.** A refused token is logged and journaled as before. A refusal in a
  later call is journaled (`mcp:cache`) and the SDK answers.
- **Only what is used.**
  - The backend has one implementation. Its `token` is passed to `open` but not checked
    again in the same process (D3); that is the interface the next stage fills, which the
    brief asked for.
  - No journal call across the seam yet (D9).

Against the roadmap: the next stage puts a transport between `agent_client` and
`agent_api`, and a remote backend behind `McpBackend`. Both slot in without touching
`Front`. The answer cache stays in `LADO_HOME` until the step that moves the agent's files.

## 4. Decisions in short

The full list is in `design.md`. The ones a reviewer meets first:

- **The token** (D2, D3). `main` asks the server half before it answers anything. Every
  server-half call checks the token again before any read, so the in-process path costs
  three HMACs per launch. The in-thread backend does not check it a fourth time.
- **The backend interface** (D4) is `load()` plus `open(token, call, record_ready) ->
  McpStream(send_line, recv_line, run)`.
  - `load` stays outside the front's lock.
  - `record_ready` keeps `mcp_ready` recorded once.
  - `run` keeps the SDK in the main thread and its error raised from `Front.run`.
- **`LADO_HOME` without state** (D5): the new leaf module `lado_home`.
- **`agent_api` lighter** (D6). The hook's heavy imports (`hooks`, `providers`) move into
  the hook functions; otherwise the first `tools/list` would wait about 25 ms more.
- **Compatibility** (D8). `mcp_server.build`/`serve` and `mcp_stdio.tool_set`/
  `instructions` keep their signatures, for a process of the previous release that imports
  the new `mcp_server` in its first second.
- **The journal stays local** (D9). On an error, the front still imports `telemetry`.

## 5. Tests

| Requirement | Layer | Test |
|---|---|---|
| The front reaches state only through the server half | unit | `tests/test_lazy_imports.py` (red first); `tests/test_mcp_halves.py`: the cache key from the server half's tool set, `mcp_ready` through the call, once |
| The server half checks the token before any state | unit, integration | `tests/test_mcp_halves.py` (spies on `state.get_agent`, `state.add_event`; red with the check removed); `tests/test_mcp_stdio.py`'s tests of `main` unchanged; `tests/integration/test_mcp_start.py`: a wrong token exits before `initialize` |
| The front talks to its backend through one interface | unit, integration | `tests/test_mcp_halves.py` with a fake backend; `tests/test_mcp_stdio.py`, `tests/test_mcp_server.py`, integration `test_mcp_start.py`, `test_mid_turn_messages.py` unchanged |
| An agent configured by the previous release keeps its tools | integration, manual | `tests/integration/test_mcp_start.py`: a real `lado mcp` from `base.mcp_server`'s command and environment, with and without a token, lists and calls `list_agents`; the manual check's update in place |
| Real CLIs | smoke, live | `tests/smoke/probe_mcp.py` and the tool-call smoke in CI; `make test-live-local`, the four CLIs, on the pull request's head |

**The time.** The probe of the fast-start change runs 20 warm starts on main and on the
branch, and the pull request records both medians. If the branch is more than 30 ms slower,
the build stops and asks.

## 6. The manual check

The pull request carries the checklist from its first push. It runs on two machines, both
natively, by the same list:

- on the human's macOS, with an agent of their choice;
- on the Linux host, by the supervisor, with Kilo.

An agent on another machine can follow it, and no step depends on one CLI.

Setup:

1. **A separate clone.** Make a separate clone of the repository and run `git switch <the
   pull request's branch>` there. The human's working copy is never switched.
2. **Leftover variables.** Run `env | grep -E 'LADO_|OPENROUTER|ANTHROPIC|CLAUDE_CODE'`,
   then `unset` what earlier checks left.
3. **What was there before.** Note it, for the cleanup:
   - whether `~/.lado` exists;
   - whether the tool `lado` is installed (`uv tool list`), and at which version.
4. **A trial home.** Run `export LADO_HOME=$(mktemp -d)` and use a trial repository.
   - The real `~/.lado/lado.db`, tokens and keys are never attached or printed.
   - The agents' logins come from the CLIs' own folders, as in any session.
5. **The starting version.** Install the last release on PyPI: `uv tool install --force
   lado==0.49.0`, or the newest version `pip index versions lado` names.
6. **The branch's build.** In the clone, run `make dist`, then `uv tool install --force
   dist/lado-*.whl`.
   - Its `lado --version` is the release's.
   - Tell the build by the install's `direct_url.json`: a `file://…/dist/lado-…whl` URL,
     under `uv tool dir`'s `lado/lib/python*/site-packages/lado-*.dist-info/`.
7. **The session.** `lado start <trial repo>` with the default kit. A read-only agent is
   not needed: nothing here depends on the role.
   - If one is wanted, take a local kit of one role with `read_only: true`, together with
     the default kit: `--kit default --kit <it>`. Do not take a kit that needs a tracker.

Steps:

1. **Update in place.**
   1. Start the session on the release and spawn a worker.
   2. Install the build without stopping the session.
   3. Restart `lado ui` if it runs: its server process keeps the old code.
   4. The agents keep working and call LADO's tools:
      - a message to the worker is delivered;
      - the worker reports to the supervisor;
      - an agent writes an artifact.
   5. `hooks.log` shows no `agent token refused`. Each agent launched by the release may
      write one `no agent token` line at `lado stop`.
2. **Restart.**
   1. Run `lado stop`, then `lado start`.
   2. Each agent becomes ready as before: the supervisor's first turn has LADO's tools.
   3. Each agent of the session calls at least one tool. Spawn a worker, and have it
      report and write an artifact.
3. **The way back.**
   1. Run `lado stop`, then `uv tool install --force lado==<the starting version>`, then
      `lado start`.
   2. The agents work and call tools. There is no schema change and nothing to restore.
      The configs are as the release writes them, so a way back without the stop would work
      too. The check keeps the usual order.
4. **The cleanup.** Leave the machine as it was before the check:
   1. Run `lado stop`.
   2. Remove the trial `LADO_HOME` and the trial repository.
   3. Put back the `lado` tool that was there before. If there was none, uninstall it
      (`uv tool uninstall lado`).
   4. If `~/.lado` did not exist before, remove it with the logins LADO took over into it:
      `lado uninstall`, or `uv tool uninstall lado` and the folder.
   5. Unset the variables the check exported.

`lado update` installs from PyPI only, so it stays an open check until the release
candidate.

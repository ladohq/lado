Task: LAD-436

## Why

Since 0.52.0 an agent's hooks and `lado mcp` reach LADO through `lado server` over the
Agent API's socket (`server` mode). The old way stays behind a variable:
`LADO_AGENT_API=inprocess` runs the server half inside the agent's own processes, and a
`lado loop` process per session runs its passes. Keeping both costs on every change: each
rule of `openspec/specs/agent-api` is written twice, the integration tests run in both
modes (three more CI shards per Python, a test plugin, a marker on about a hundred tests),
`lado update` records and replays each session's mode, and the agent side keeps a path that
imports LADO's state and computes its paths. The coming work on session isolation needs an
agent side that reaches LADO only through the Agent API; the in-process path is the
opposite of that, so it goes first, and the rest is built on `server` mode alone.

Root cause: the in-process path was kept as a way back while `server` mode proved itself
(0.52.0's CHANGELOG: "For now `LADO_AGENT_API=inprocess` brings the old way back"). It has
done its job; nothing in LADO needs it.

Options weighed (`design.md` D1):

- A (taken): remove the mode whole in one pull request, the variable included; sessions of
  either old kind resume silently in the one way left; an agent left running on old
  in-process settings by an upgrade outside `lado update` fails cleanly with one clear
  line and no fallback. Long-term cost: none kept; a one-time grep-able removal.
- B: two pull requests, the switch and CI first, the dead code second. Same end state;
  only worth it if the first one passes ~600 added non-test lines (the human's threshold).
- C: keep `LADO_AGENT_API` as a deprecated no-op that warns, or a fallback for old agents
  that finds LADO's home by itself. Declined by the human: the words mean nothing to a
  user, and a fallback teaches the agent side LADO's paths, which the isolation work
  removes.

## What Changes

- **The in-process mode is gone.** Every agent's hooks and `lado mcp` reach LADO through
  `lado server`; `agent_client.mode`, the in-process calls of `agent_api` and `telemetry`
  from the client, the front's in-thread MCP backend (`InThreadBackend`, `McpBackend`,
  `McpStream`) and its answer cache under `LADO_HOME/mcp-cache` (`read_cache`,
  `write_cache`) are removed.
- **`LADO_AGENT_API` is gone.** Set in LADO's environment it is ignored: no warning, no
  `lado doctor` line, no refused launch. `LADO_AGENT_API_ADDRESS` stays, its name unchanged.
- **`lado loop` is gone.** The command and the process `lado start` and `lado attach`
  launched (`loop.start`) are removed; `lado server`'s keeper runs the passes of every
  running session (`loop.passes`, `loop.wait_for_lock`, `LOCK_WAIT` stay). `lado loop` is
  an unknown command.
- **No mode is recorded or replayed.** A start records no mode in the session's record; a
  session recorded `inprocess`, or with no mode, resumes on `lado start`, `lado attach` and
  after `lado update` in the one way left, with nothing about modes in the update's plan,
  its resume commands, `lado doctor` or the UI. An update to an older release still runs
  that release's `lado start` with the updater's environment, by that release's rules.
- **An agent of an older in-process launch fails cleanly.** After an upgrade made outside
  `lado update` (e.g. `uv tool upgrade`) while sessions ran, an agent launched in-process
  by the older LADO has neither the server's address nor a queue folder. Its hooks write
  one clear line to the `hooks.log` under its environment's `LADO_HOME` ("launched by an
  older LADO: restart its session") and exit 0 printing nothing; a `lado mcp` the CLI
  starts anew there answers the handshake and empty lists, every tool call with an error
  carrying the same sentence, and writes the same line. Nothing crashes, nothing is
  queued, the agent side computes no LADO path. A restarted session works.
- **Tests and CI.** The CI dimension `inprocess`, the Makefile's `AGENT_API=`, the test
  plugin `tests/agent_api_mode.py` with `--agent-api` and the `agent_api` marker go; tests
  pinned to `inprocess` are removed or rewritten, those pinned to `server` lose the pin.
- **Docs and specs** stop naming the mode: `docs/cli.md`, `docs/design/agents.md`,
  `docs/design/agent-api.md`, `docs/design/modules.md`, `docs/testing.md`,
  `docs/install.md`, AGENTS.md, ROADMAP.md, the living specs (the delta of this change).
- **CHANGELOG** opens `## 0.53.0 (unreleased)` with `### Upgrade`: the variable is gone and
  can be removed from a profile; update through `lado update` or the UI; after an upgrade
  made otherwise while sessions ran, restart them.
- **BACKLOG.** "A stop right after a start can return before the start's loop took its
  lock" closes (no loop process any more); "The session loop and `lado update` try their
  lock for only 0.1 s" keeps only its `lado update` half, reworded.

## Scope

In: everything named above, in `src/lado/` (`agent_client.py`, `mcp_stdio.py`,
`agent_env.py`, `providers/base.py`, `runtime.py`, `runs.py`, `self_update.py`,
`doctor.py`, `cli.py`, `console.py`, `interpreter.py`, `launch_env.py`, `telemetry.py`,
`model_lists.py`, `loop.py` (the command and its process only), `server/run.py`),
`.github/workflows/ci.yml`, `Makefile`, `tests/`, the docs and specs above, CHANGELOG.md,
BACKLOG.md.

## Out of scope

- Where an agent's files live, the agent's environment, git of the server: later steps of
  the isolation work, each with its own change.
- A fallback for agents of an older in-process launch (finding `LADO_HOME` or the server by
  themselves): declined, as it teaches the agent side LADO's paths.
- A mode record kept for a rollback: 0.52.x resumes a session with no recorded mode as
  `inprocess`, which still exists there, so it works; no code keeps a record for it.
- Docker: nothing changes in LADO's image.
- History: CHANGELOG's released sections, `docs/releases/`, `docs/epics/`,
  `docs/research/`, `docs/superpowers/` and `openspec/changes/archive/` keep the old words.
- A release: none from this change; its lines go under `## 0.53.0 (unreleased)`.

## Impact

- Users: `LADO_AGENT_API=inprocess` no longer brings the old way back; `lado loop` is
  gone. Nothing else changes for anyone who updates through `lado update` or the UI.
- Version: minor (a CLI command removed, a mode removed): 0.53.0.
- Schema: none. A session's record keeps whatever mode key an older LADO wrote; it is
  ignored.
- CI: the three in-process integration shards per Python go; the longest server shard must
  stay within `main` + 5 % (median of three runs each).

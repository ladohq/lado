Task: LAD-412

## Why

Agents reach LADO in one of two ways. In `inprocess` mode each hook and each `lado mcp`
opens LADO's database and tmux itself; in `server` mode they ask `lado server` over the
Agent API's socket and touch no file of LADO. Everything now works in `server` mode: hooks,
tools, the sessions' passes, long operations, the server outliving the agent that started
it, predictable stops, updates and uninstalls, honest notices, low CPU at rest. The human
has worked in it since 2026-12-09. It is the base of the next stage: a boundary that gives a
person one session without the rest of LADO. Yet a LADO started without `LADO_AGENT_API`
still runs `inprocess`, so every user but those who set the variable still runs the old
path: one stuck session can slow the others, and the fast start of `lado mcp` does not work
with the MCP protocol of 2026-07-28 that new Claude Code versions speak (it works in
`server` mode since 0.51.0).

Root cause: "unset" means `inprocess`, read in several places: the client's mode
(`agent_client.mode`), the launch's environment (`providers.base.agent_api_env`), the
session's record (`runtime.recorded_environment`), `lado start`'s server check, the tool
timeout, the printed resume command, `lado doctor`.

Options weighed for where the default flips:

- A (taken): LADO's launch decides. Unset in LADO's own environment means `server`, and
  every launch writes the mode it chose into the agent's environment, `inprocess` too. The
  client keeps reading an unset variable as `inprocess`: only an agent launched by a LADO
  before this change lacks it, and that agent was launched `inprocess`. Long-term cost: one
  function names LADO's mode for a launch; it goes with the old path (removal of
  `inprocess`, the next stage).
- B: flip the client's fallback as well. Long-term cost: none in code, but an agent
  launched before the change, whose package is replaced under it by hand (not by
  `lado update`, which stops the sessions), would look for a socket it has no address
  for, queue its events and never reach LADO until restarted.
- C: set `LADO_AGENT_API=server` in the installers, the image and CI instead of the code.
  Long-term cost: a second source of truth; a LADO installed with `uv tool` or `pipx`
  by hand stays on the old path.

What the update does to sessions recorded `inprocess` (the human's decision): the update
from 0.51.0 is run by 0.51.0's own code, which resumes every session in the updater's
environment, not in its recorded mode; without the variable, the new release's `lado start`
records `server`. A container's new image resumes its sessions in the server's own
environment, and a stopped session resumed from the UI or by `lado start` takes the starting
process's mode: `server` as well. Only a session the human started with
`LADO_AGENT_API=inprocess` stays in it, also at later updates, as chosen.

## What Changes

- **`server` is the default Agent API mode.** A LADO started without `LADO_AGENT_API`
  launches its agents in `server` mode: `lado start` (every form), the UI's new session and
  resume, an agent's `start_session` and `spawn_worker`, the container's resume.
  `LADO_AGENT_API=inprocess` is the temporary way back; an unknown value is refused as now.
- **Every launch writes its mode into the agent's environment**, `inprocess` included; an
  agent whose environment lacks it (launched before this change) runs `inprocess`.
- **A session records `server` when started without the variable**; the server takes its
  passes, and no `lado loop` runs for it.
- **A rollback to a release before this change resumes the sessions `inprocess`**, unless
  the updater's own environment sets `LADO_AGENT_API`: the way back gives back the old
  behaviour. An update between releases that both default to `server` keeps each session's
  recorded mode, as now.
- **`lado doctor`'s `LADO server` check fits a server that runs only while sessions do.**
  With no server and no `server`-mode session running it says so as `info`; `FAIL` only
  while `server`-mode sessions run without it. Its line no longer names
  `LADO_AGENT_API=server`.
- **The refusal of `lado server stop`** names the sessions "started in server mode", not
  "started with LADO_AGENT_API=server".
- **Tests and CI**: the integration tests run `server` by default (`--agent-api`,
  `make test-integration`), and `inprocess` stays a dimension of CI with the variable set
  explicitly; the UI, smoke, container and live tests run on the default.
- **Docs**: docs/install.md, docs/cli.md, docs/design/agent-api.md, docs/design/agents.md
  and docs/design/modules.md say the server always runs while a session does, why, and
  that `LADO_AGENT_API=inprocess` is the temporary way back; the spec agent-api's
  "default mode" becomes "`inprocess` mode".
- **CHANGELOG.md** under 0.52.0 (unreleased): the line the human chose, and the 0.52.0
  lines that start "With `LADO_AGENT_API=server`" rewritten for the default.

## Out of scope

- Removing the old path (`InThreadBackend`, the front's cache, `lado loop`, CI's
  `inprocess` dimension): the first step of the next stage, so the way back stays while
  the default is new.
- A faster cold start of the server (about 2.3 s on the slower Linux machine): its own
  task if the checks of this change show it often matters.
- A mark or a hint for sessions still in `inprocess` mode: the update and every resume
  move sessions by themselves; only a session started with `inprocess` on purpose stays,
  as chosen (the human's decision).
- A notice in the UI when an agent's hooks could not reach the server: the UI is served by
  the same server and already shows "reconnecting…" while it is down; the record stays in
  `lado log` (the human's decision).
- The release itself: a separate action the human starts after the merge, by
  docs/release.md (an RC first); this pull request bumps no version and dates nothing.
- The nested `connect()` under a kept connection and the later remarks of earlier reviews,
  `close_viewers` at `lado stop`, the flaky tests already in the tracker.

## Impact

- `src/lado/agent_client.py`, `src/lado/providers/base.py`, `src/lado/runtime.py`,
  `src/lado/self_update.py`, `src/lado/doctor.py`, `src/lado/server/run.py`;
  `tests/conftest.py`, `tests/agent_api_mode.py`, `tests/integration/conftest.py`,
  `Makefile`, `.github/workflows/ci.yml`.
- Docs: docs/install.md, docs/cli.md, docs/design/agent-api.md, docs/design/agents.md,
  docs/design/modules.md, CHANGELOG.md.
- Specs: agent-api, doctor, server-stop; and the words "the default mode", meaning
  `inprocess`, in artifact-files, container, mcp-front-halves, mcp-server-start,
  session-stop and test-processes (whose `--agent-api` now defaults to `server`).
- No schema change, no MCP tool, no new dependency. It changes how LADO talks to the agent
  CLIs by default: the live run of the four CLIs is required. A minor change (the default
  behaviour), under 0.52.0 (unreleased), whose heading is already a minor.

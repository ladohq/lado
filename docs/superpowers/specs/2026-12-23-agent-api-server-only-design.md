# One way for agents to reach LADO: design

Task: LAD-436. Change: `openspec/changes/agent-api-server-only/`.

## What the user sees

- Nothing, for anyone who updates through `lado update` or the UI's update button: their
  sessions come back as they were and keep working. A session started the old way
  (`LADO_AGENT_API=inprocess`) or before LADO had modes resumes through `lado server` like
  any other; no line about modes is printed by the update, `lado start`, `lado attach`,
  `lado doctor` or the UI.
- `LADO_AGENT_API` no longer does anything. Left in a shell profile it is ignored without a
  word; CHANGELOG says it can be removed.
- `lado loop` is gone: `lado loop <session>` is an unknown command. Nobody typed it (LADO
  started it in the background); the server runs every session's background passes.
- After an upgrade made another way (`uv tool upgrade lado`, `pip install -U lado`) while
  sessions ran, agents started the old way by the older LADO lose their link to LADO until
  their session restarts. They do not crash: each of their hooks writes one line to
  `hooks.log` (in LADO's folder, `~/.lado` by default) saying the agent was launched by an older LADO and its
  session must be restarted, and their LADO tools, if the agent's CLI restarts them, answer
  every call with the same sentence. CHANGELOG's Upgrade section says: update through
  `lado update` or the UI, and restart sessions after an upgrade made otherwise while they
  ran.
- Going back with `lado update 0.52.0` still works; the sessions resume on 0.52.0.
- Docker: nothing changes.

## Why now

The coming isolation work needs an agent side that reaches LADO only through the Agent
API and knows none of LADO's paths. The in-process path is the opposite (the agent's
process imports LADO's state and computes `LADO_HOME`'s files), and every rule written for
both modes doubles the cost of each change after it. `server` mode has been the default
since 0.52.0.

## Options

| Option | What | Long-term cost | Verdict |
|---|---|---|---|
| A | Remove the mode whole, in one pull request; old agents fail cleanly with a clear line | none kept | taken |
| B | Same, in two pull requests (switch and CI, then dead code) | one more review round | only past ~600 added non-test lines |
| C | Keep the variable as a warned no-op, or a fallback that lets old agents find LADO's home | a reader and a path the isolation work must remove again | declined by the human |

Held against the roadmap: the next stages (one session shared without the rest of LADO;
an executor apart from the panel) build on the Agent API as the agent side's only door;
this change makes it so. Against the design principles: neutral core (all four CLIs reach
LADO the same way, nothing provider-specific changes), one source of truth (the mode's
record and its replay go), no silent drops (the old agent's failure is a line in
`hooks.log` and an error on every tool call, never a quiet nothing), only what is used
(the cache, the backend, the plugin and the CI dimension served only the old path).

## How

The decisions are numbered in the change's `design.md`: D2–D4 the old launch's notice
(told by a missing server address; one `hooks.log` line per hook event; a `lado mcp` that
answers with the notice instead of exiting), D5–D6 the client and front without a mode,
D7–D9 launch, record, resume and `lado loop`, D10–D12 tests, CI and its time, D13 why no
experiment, D14 the manual check.

## Tests

Per requirement, at the lowest layer that catches it (design.md D11): integration tests
with the fake agent for the old launch's hooks and `lado mcp`, for the resume of old
records through `lado update`'s process and for `LADO_AGENT_API` ignored at `lado start`;
unit tests for the client's notice, the update's plan and resume environment and the
unknown `lado loop`. Regression: `make test`, the changed integration files, CI's full
integration run, the CI time measured by medians.

## Leftovers named now

- Not checked by tests: an agent of 0.51.x or older left running by an outside upgrade
  (same missing address, same notice; covered by the manual check's 0.52.0 case only).
- Declined: a fallback for old agents; a mode record for rollbacks; a warning about the
  variable.
- Out of scope: the agents' files, environment and the server's git (later changes).

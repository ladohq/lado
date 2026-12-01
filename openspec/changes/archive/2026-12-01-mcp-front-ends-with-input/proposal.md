Task: LAD-338

## Why

Symptom: in CI run 46505238396 (PR #387, 2026-11-30), job `smoke macos-latest kilo`, first
attempt, the teardown of
`tests/smoke/test_smoke.py::test_a_kits_mcp_server_sees_the_project_s_variable[kilo]` failed
with "processes left after the test, killed: … lado.mcp_stdio". Kilo itself had ended: it
carries the test's `LADO_HOME` and would have been named too. The teardown took 11.85 s, the
sweep's full `WAIT` of 10 s (`tests/leftovers.py`) and the kill. The rerun passed. Among the
29 CI runs rerun since 2026-11-14 (every failed job of their earlier attempts read by the
analyst) it is the only such leftover. The test is the one smoke test that stops its session
right after a worker's start: it waits only for the kit's probe server to write its file,
so the worker's `lado mcp`, started by Kilo at the same moment, is most likely still in its
own start when `lado stop` comes.

Cause: `lado mcp` does not end when its client closes its input; it ends only once its
backend has finished. In `mcp_stdio.Front`:

1. While the SDK loads (`Front.run`, `self._backend.load()`), the end of the input is only
   queued (`_read` puts `None` into the backlog). The front then finishes the load, opens
   the backend (`server.build`, which reads `lado.db`), runs the SDK, hands it the backlog
   and the cache's check requests, and ends when the SDK has answered them all. Measured
   in LADO's container (16 CPUs, idle): `lado mcp` ends 0.3 to 1.4 s after its input is
   closed during the load, 0.07 s after it. That time grows with the machine's load. This
   test ran 92 s on the macOS runner and 10 s in the container.
2. The thread that reads the input first asks the server half for the tool set
   (`_prepare`: `mcp_tool_set`, a read of `lado.db`), and under the front's lock it records
   `mcp_ready` (`_record_ready`, a write). Both can wait up to `state`'s 10 s busy timeout
   while other processes write, as they do during `lado stop`. Until then the thread reads
   no line, so it does not see the end of the input either.
3. While a tool call runs, the SDK ends only after the call returns. Measured: with
   `list_agents` slowed to 20 s by a test wrapper, `lado mcp` ended 17.6 s after its input
   was closed, 3 s into the call. Nothing bounds it.

Why only on macOS: a probe MCP server under Kilo 7.8.8 in tmux, in LADO's container (Linux),
showed what Kilo does when its tmux server is killed. Kilo closes the server's input 17 ms
later. 0.3 s after that the server gets SIGHUP, which Linux sends to the whole session
when its leader exits. `lado mcp` installs no handler for SIGHUP, so on Linux it dies then,
whatever the front is doing. That is why the Linux smoke never shows the leftover; eight
local runs of the test passed. The human ran the same probe on macOS 27.0 (arm64, Kilo 7.8.3,
tmux 3.7c) three times on 2026-12-01. The server's input ended 66 to 189 ms after
`kill-server`. No SIGHUP, SIGTERM or SIGINT came, although the server shared Kilo's session,
process group and terminal. The server lived on until its own 20 s timer. So on macOS the
end of the input is the only signal a CLI's MCP server gets, and whatever holds `lado mcp`
after it keeps the process alive.

The MCP stdio transport ends a server by closing its input, and then waits for the server
to exit. The client reads no answer after that: Claude Code and the MCP TypeScript SDK send
SIGTERM, then SIGKILL, when the server does not exit in time.

Options weighed (the long-term cost of each):

- **A (taken).** At the end of its client's input the front ends the process at once, in
  every state:
  - it does not wait for the SDK's load, the backend's open, or a call in progress;
  - a line already being written to the client is written whole first;
  - the end is seen by a thread that only reads the input, so no read of state, lock or
    load can hold it back.

  Cost: a tool call still running when its agent exits is cut where it is. That already
  happens on Linux (SIGHUP) and with a CLI that sends SIGTERM. In the server mode that
  comes next, the server finishes what its client gave up (agent-api, "Both sides keep
  deadlines, and the server finishes what a client gave up"), so the rule then costs
  nothing. It is one rule for every CLI and every backend, inside `mcp_stdio.py`.
- **B.** End at once only when no request awaits an answer; let a call in progress finish.
  Cost: the process lives as long as the call does, with no bound. A bound would be a wait
  tuned to the sweep, which the task forbids. It also needs bookkeeping of the requests
  that wait for an answer, which the server mode makes moot.
- **C.** Watch the parent CLI and end when it is gone. Cost: it treats the symptom. It does
  not help while the CLI lives but has closed the input, and each OS needs its own way to
  watch the parent.

## What Changes

- `src/lado/mcp_stdio.py`: one thread reads the client's input and does nothing else.
  It hands each line, in order, to the thread that handles it (the cache, the backlog, the
  SDK), as today's reader does. At the end of the input it ends the process with code 0
  through the front's `die`:
  - after any line being written to the client is complete;
  - after any cache file being written is complete;
  - before the SDK has loaded, before the backend is opened, and while a call runs.

  The module's and `Front`'s docstrings say so. `run()` still raises an error of the
  backend's load, open or run, as before.
- `tests/test_mcp_stdio.py`: the front ends at once at the end of its input in each of its
  states, and its test client stops waiting for the stream's end after the input ends.
- `tests/integration/test_mcp_start.py`: the real `lado mcp`, started as a CLI starts it,
  ends promptly at the end of its input during its start and during a slow tool call.
- `docs/design/agents.md`: how `lado mcp` ends, and what Kilo was measured to do to its MCP
  servers at its exit, on Linux and on macOS.
- `docs/design/modules.md`: the line on `mcp_stdio.py` names the rule, if it describes how
  the front ends.
- `CHANGELOG.md`: a line under Fixed. A fix only, so a patch.

## Scope

- `src/lado/mcp_stdio.py` and its tests; the docs and CHANGELOG lines above.

## Out of scope

- `tests/leftovers.py`'s `WAIT`: the task forbids hiding the leftover behind a longer wait.
- A SIGHUP or SIGTERM handler in `lado mcp`: the default action already ends the process.
- The agent CLIs, `providers/`, `runtime.py` (`lado stop`), tmux: the fix holds for any
  CLI. Changing them would grow the task: a question to the human, as the task says.
- The Agent API's protocol and its server mode (M2a): decided apart. The rule here is
  written for any backend.
- Other CLIs: the same rule covers them. No other CLI's leftover was seen, so none is
  checked by hand beyond the live run below.
- Option B (letting a call finish) and option C (watching the parent): above.

## Acceptance criteria

- AC-1: At the end of its client's input `lado mcp` ends with code 0 without waiting for its
  backend, in each state: before its first line, while the SDK loads (with the handshake
  answered from the cache), while the reading of its tool set waits, once the SDK is up
  and idle, and while a tool call runs. The unit tests of the states where something is
  held (the load, the tool set, the call) fail without the fix; all pass with it.
- AC-2: A real `lado mcp`, started as a CLI's config starts it, ends within 2 s of its input
  being closed right after its start, and within 2 s while a tool call runs that a test
  wrapper slows to 20 s. Before the fix the second case takes about 17 s. The build report
  quotes both.
- AC-3: Nothing else changes: the cache, `mcp_ready`, the token check at the start, and the
  answers to a client that keeps its input open. The existing tests of `test_mcp_stdio.py`
  and `tests/integration/test_mcp_start.py` pass. The front still loads none of LADO's
  state (`tests/test_lazy_imports.py`).
- AC-4: `make lint`, `make test`,
  `uv run pytest -m integration -n0 tests/integration/test_mcp_start.py` and
  `openspec validate mcp-front-ends-with-input --strict` pass. The pull request's CI is
  green, the Kilo smoke on macOS included.
- AC-5: The live run that a change of `lado mcp` needs (Claude Code and an OpenRouter CLI,
  `live.yml`) passes.
- AC-6: Checked by hand after `lado stop`, on macOS by the human and on Linux with Kilo by
  the supervisor: no `lado mcp` of the stopped session is left. `docs/design/agents.md`
  records what the macOS probe showed.

## Impact

- `src/lado/mcp_stdio.py`, `tests/test_mcp_stdio.py`, `tests/integration/test_mcp_start.py`,
  `docs/design/agents.md`, `docs/design/modules.md` (if needed), `CHANGELOG.md`.
- Users: an agent's `lado mcp` no longer outlives the agent on macOS. A LADO tool call
  that is still running when its agent exits is cut, as it already is on Linux.
- Patch release: a fix, with no API, schema, MCP tool, CLI or UI change.

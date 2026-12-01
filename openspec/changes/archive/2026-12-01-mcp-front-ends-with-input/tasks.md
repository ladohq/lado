## 1. Tests first

- [x] 1.1 `tests/test_mcp_stdio.py`: one test for each state of AC-1. Each closes the
  client's input and asserts that `die(0)` comes within 1 s:
  - no line sent;
  - the handshake and `tools/list` answered from the cache, the load held (`_Loader(False)`);
  - `agent_client.mcp_tool_set` held on an event;
  - the SDK up and idle;
  - a LADO tool held on an event mid-call (e.g. `state.status_since` patched for
    `list_agents`), with no answer to the call sent.

  `_Client.close()` takes the code from `die` and stops waiting for the stream's end. Run
  them before the fix: the three with something held (the load, the tool set, the call)
  fail. Quote the failures in the build report. A test whose code may come from `run()`
  instead of `die` tells the two apart.

  And one test for each thing finished first: a write to the client held, and a cache
  write held. Each closes the input meanwhile and asserts that `die` does not come until
  the write is let go. Each fails when its lock is taken out of the reader's end.
- [x] 1.2 `tests/integration/test_mcp_start.py`: the real `lado mcp`, started as a CLI's
  config starts it (`_process`):
  - its input closed right after the handshake: it ends within 2 s, with code 0;
  - its input closed during a `list_agents` call that a wrapper (a small script under
    `tests/`, run instead of the module, calling `mcp_stdio.main` with the tool held for
    20 s) keeps running: it ends within 2 s, with code 0, and the call gets no answer.

  Before the fix the second case takes about 17 s. Quote both runs (AC-2).

## 2. The front

- [x] 2.1 `src/lado/mcp_stdio.py`: a reader thread that only reads lines and queues them in
  order, and a thread that handles them (today's `_prepare` and `_take`) (D1). At the end
  of the input the reader takes the wire lock and the cache-write lock and calls
  `self._die(0)` (D2). `run()` keeps raising a backend's error (D3). The module's and
  `Front`'s docstrings say how the front ends. Check: 1.1 and 1.2 pass, and so does every
  other test of `tests/test_mcp_stdio.py`, `tests/test_lazy_imports.py` and
  `tests/integration/test_mcp_start.py` (AC-3).

## 3. Docs

- [x] 3.1 `docs/design/agents.md`, the paragraph on `lado.mcp_stdio`: at the end of its
  client's input `lado mcp` ends at once, in every state, and a call in progress is cut.
  Under "Hook events by CLI", Notes: what Kilo 7.8.8 does to its MCP servers at its exit,
  as measured. On Linux it closes their input within about 20 ms, and SIGHUP follows
  0.3 s later (Linux, Kilo 7.8.8). On macOS 27.0 arm64 it closes their input within 66 to
  189 ms, and no signal follows (Kilo 7.8.3, tmux 3.7c, three runs, 2026-12-01). Name the
  probe as the evidence. Check: read it.
- [x] 3.2 `docs/design/modules.md`: the entry on `mcp_stdio.py`, if it says how the front
  ends. Check: read it.
- [x] 3.3 `CHANGELOG.md`, `## 0.49.1 (unreleased)`, under Fixed: **No `lado mcp` left after
  its agent exits.** An agent stopped while LADO's tools were still loading, or during a
  tool call, could leave its `lado mcp` running on macOS; it now ends as soon as the agent
  lets go of it.

## 4. Checks

- [x] 4.1 `make lint`, `make test`,
  `uv run pytest -m integration -n0 tests/integration/test_mcp_start.py`,
  `openspec validate mcp-front-ends-with-input --strict`, and the trial archive of the
  settings (AC-4).
- [x] 4.2 The pull request's CI green, `smoke macos-latest kilo` included. The description
  names the cause and carries the manual check's instructions:
  - the branch, the folder, the commands and the expected result;
  - a trial `LADO_HOME` and its own tmux socket;
  - `env | grep -E 'LADO_|OPENROUTER|ANTHROPIC|CLAUDE_CODE'` and `unset`;
  - the cleanup.

  (AC-4)
- [x] 4.3 The live run for a change of `lado mcp` (Claude Code and an OpenRouter CLI,
  `live.yml`) (AC-5). Run here by `make test-live-local` (Claude Code and Kilo), as
  `live.yml` has no key on a pull request's branch.
- [ ] 4.4 The manual check after `lado stop`: macOS by the human, Linux with Kilo by the
  supervisor. No `lado mcp` of the stopped session is left (AC-6). Not the developer's:
  the human and the supervisor run it from the pull request's instructions.

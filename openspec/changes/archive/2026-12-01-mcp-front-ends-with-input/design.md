## Context

`lado mcp` (`src/lado/mcp_stdio.py`) is a front and an MCP backend in one process. The
front's reader thread (`Front._read`) first asks the server half for the tool set
(`_prepare`), then reads the client's lines and handles each under the front's lock
(`_take`: the cache's answers, `mcp_ready`, the backlog). At the end of the input it queues
`None` for the SDK. The main thread loads the backend, opens it, runs the SDK until the SDK's
input ends, joins the writer and returns 0. A failure of a front thread ends the process
through `die` (`os._exit`), because daemon threads and the SDK's event loop would otherwise
keep it alive. The proposal has the cause and the measurements.

## Goals / Non-Goals

Goals: the end of the client's input ends the process at once in every state, with any
backend; nothing half written is left on the wire or in the cache.

Non-goals: finishing a tool call after its client left (option B); a signal handler; any
change outside `mcp_stdio.py` and its tests.

## Decisions

- **D1. A reader that only reads.** One thread reads the input's lines and puts each, in
  order, on a queue. A second thread takes them and does today's `_prepare` and `_take`.
  A wait for state, the lock or the load holds only the second thread, so the reader sees
  the end of the input as soon as it comes. Why: the cause's second part is a reader that
  reads `lado.db` before its first line and writes it under the lock. Moving the reads
  elsewhere keeps their order and their meaning.
- **D2. The end is `die(0)`, guarded.** At the end of the input the reader takes the
  front's wire lock and a lock held around each cache write, then calls `self._die(0)`.
  `_die` flushes stderr and calls `os._exit`. Why `os._exit`: the main thread may be in the
  SDK's import or in `anyio.run`, and the SDK's worker threads are not daemons, so neither
  a return nor `sys.exit` ends the process at once. Why the locks: the client must never
  get half a line, and the cache folder must not keep `.tmp` files (`write_cache` keeps
  only `*.json` tidy). Both are local writes that take milliseconds.
- **D3. `run()` keeps its contract.** An error of the backend's load, open or run is still
  raised from `run()`, and `main` still ends with its traceback. When the input has ended
  first, the process has already exited and nothing is raised. The path in which the SDK
  ends by itself (`stream.run()` returns) still closes the wire and returns 0.
- **D4. Tests at two layers.** Unit tests (`tests/test_mcp_stdio.py`) drive `Front` in a
  thread with `die` recorded. They cover each state of AC-1:
  - no line yet;
  - the load held with the handshake answered from the cache;
  - `agent_client.mcp_tool_set` held on an event;
  - the SDK up and idle;
  - a LADO tool held on an event while it runs.

  In each, `die(0)` comes within a second of the input's end. The test client's `close()`
  takes the code from `die` and stops waiting for the stream's end, which a recorded `die`
  never brings. An integration test (`tests/integration/test_mcp_start.py`) runs the real
  `lado mcp` as a CLI's config starts it. It shows that `os._exit` ends the real process
  with the SDK's threads in it. A test wrapper runs `mcp_stdio.main` with one tool held,
  the way the analyst measured. Behaviour that crosses a process boundary gets a process
  test. AGENTS.md, Testing.
- **D5. No wait was changed.** `tests/leftovers.py`'s `WAIT` and `state`'s busy timeout
  stay. The leftover goes away because of its cause, not because of a longer wait.

## Risks / Trade-offs

- A LADO tool cut in the middle by the agent's exit (e.g. `spawn_worker` making a worktree)
  can leave its work half done. The same cut happens today on Linux by SIGHUP and with any
  CLI that sends SIGTERM, so no new state arises; each SQLite transaction is still atomic.
  The server mode removes the risk.
- A client that half-closes its input and still waits for answers loses them. MCP's stdio
  transport has no such client: the client closes the input to end the server.

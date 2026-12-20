# The MCP front answers from the server: implementation plan

**Goal:** in `server` mode `lado mcp` relays the MCP protocol's housekeeping to
`lado server`, whose SDK makes every answer for the token's agent and the client's protocol
version (handshake and 2026-07-28); the front loads no SDK until a tool call and keeps no
cache; `agent_api` no longer loads `mcp_stdio`; the front's exit is not held by a client
that stopped reading (both modes); the default mode otherwise unchanged.

**Architecture:**
- `mcp_server.py`: the SDK's messages for one housekeeping request on a built server (D1).
- `agent_api.py`: `tool_set` (moved in, D7), `mcp_answer` with the built servers kept per
  agent and launch (D2).
- `server/agent_socket.py`: the route `POST /mcp/answer` (D1).
- `agent_client.py`: `mcp_answer`, the front's retry rule (D3).
- `mcp_stdio.py`: the server-mode front (relay, kept `initialize`, lazy backend,
  `mcp_ready`), the bounded write at the input's end (D3-D6, D8).

**Tech stack:** Python 3.10+ standard library in the front (`json`, `threading`,
`http.client` through `agent_client`), the MCP SDK 2.3 in the server, pytest, the
integration tests' fake agent and real `lado server` (`--agent-api server`).

**Spec:** `openspec/changes/mcp-front-answers-from-server/` and
`docs/superpowers/specs/2026-12-07-mcp-front-answers-from-server-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema change (one needed: ask the lead).
- The front's modules import no MCP SDK at import time, in either mode
  (`test_mcp_stdio.py`'s existing import test keeps holding).
- The first `tools/list` in `server` mode slower than on `main` (median of 20), or the
  default mode's `lado mcp` start or hook over 10 % slower than `main` → stop and ask the
  human.
- Live runs over $1 in total: stop and ask the human.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- Each negative test is run red before its fix, and the build report says so.
- Tests and manual checks write only under their own temporary folders; never the working
  `lado` tmux socket or the human's `LADO_HOME`.
- A scope that grows: ask the human "still this task, or a new one?".

## Review focus

1. A handshake client's tool call after the relayed handshake: the SDK must get the
   replayed `initialize` and `notifications/initialized` before the call, and the client
   exactly one `initialize` answer (Task 5).
2. The SDK's per-request session for a 2026-07-28 request: `resultType` and the server
   stamp in `_meta` as the stdio SDK gives them; `subscriptions/listen` acknowledged with
   the client's id as its subscription id, then held (Task 2, Task 6).
3. The order of the client's lines: a housekeeping request waiting on the server must not
   let a later line overtake it (one handling thread, as now) (Task 4).
4. The input's end while a relay request waits on the server: the process ends at once
   (the reader never takes a lock the relay holds) (Task 4, Task 6).
5. A memoized SDK server of a launch that ended: a new instance builds a new one, and a
   token of the old launch is refused before the memo is read (Task 3).

---

### Task 1: Baseline and the red tests

**Files:**
- Modify: `tests/test_mcp_stdio.py`, `tests/integration/test_mcp_start.py`

- [ ] **Step 1:** Measure on `main` in LADO's container (tasks.md 1.1): a throwaway script
  outside the tree starts `lado mcp` as `test_mcp_start._process` does, sends a
  handshake `initialize` (2025-06-18) then `tools/list`, or a 2026-07-28
  `server/discover` then `tools/list` (with `_meta` `io.modelcontextprotocol/protocolVersion`
  and the client capabilities the SDK requires), and times process start → the
  `tools/list` answer; 20 runs each, each mode; the median and p95 into the build report.
- [ ] **Step 2:** Write the tests of tasks.md 1.2, `xfail(strict=True)` in `server` mode
  where they fail on `main`. Shapes:

```python
def test_a_server_mode_front_answers_without_the_sdk(...):
    # the front with a fake server half that answers /mcp/answer, a backend whose
    # load() blocks on an Event: initialize and tools/list are answered, load not called


def test_a_2026_client_lists_the_tools_before_any_sdk(...):  # integration, server mode
    # server/discover, subscriptions/listen, tools/list: three answers (listen: its ack),
    # the process prints its sys.modules on SIGUSR1 or the test reads /proc/<pid>/maps
    # for no mcp package path; mcp_ready once; no LADO_HOME/mcp-cache


def test_a_client_that_stops_reading_does_not_hold_the_exit(...):  # both modes
    # fill the pipe: keep requesting ping/tools/list without reading until a write blocks,
    # close stdin, the process ends with 0 within 2 s


def test_the_server_half_loads_no_front():
    # python -c "import lado.agent_api, sys; print('lado.mcp_stdio' in sys.modules)" -> False


def test_no_server_at_the_start_ends_lado_mcp_within_11_s(...):  # integration, server
    # LADO_AGENT_API_ADDRESS to a dead socket, no LADO_HOME: exit != 0 within 11 s,
    # "LADO server is unreachable" on stderr (green on main: say so in the report)
```

- [ ] **Step 3:** Run them on `main`'s code, keep the red output for the build report;
  commit (`Red tests of the server-mode MCP front (LAD-379)`).

### Task 2: The SDK's answer to one request

**Files:**
- Modify: `src/lado/mcp_server.py`, `tests/test_mcp_server.py`

- [ ] **Step 1:** Write unit tests: for each method of `HOUSEKEEPING`, in a handshake era
  (2025-06-18, after an `initialize`) and in 2026-07-28, `answer(server, request,
  initialize)` returns the same messages the stdio SDK writes for the same requests
  (`serve` over pipes, as `InThreadBackend` does); `subscriptions/listen` gives its
  acknowledgment and no result; an unknown method is refused before the SDK.
- [ ] **Step 2:** Implement `answer` in `mcp_server.py` on the SDK's low-level server
  (`server._lowlevel_server`, as `serve` uses), a session per request over memory streams:
  handshake requests after the given `initialize` and `notifications/initialized`, a
  2026-07-28 request alone; collect what the SDK sends until the request's result or
  error, or for `subscriptions/listen` until its acknowledgment; close the session.
- [ ] **Step 3:** `make test`; commit.

### Task 3: The server half and the route

**Files:**
- Modify: `src/lado/agent_api.py`, `src/lado/mcp_stdio.py`, `src/lado/mcp_server.py`,
  `src/lado/server/agent_socket.py`, `tests/test_agent_socket.py`, `tests/test_mcp_stdio.py`

- [ ] **Step 1:** Move `tool_set` (and `SUPERVISOR`'s use) into `agent_api`; `mcp_server`
  and the tests take it from there; `agent_api` imports no `mcp_stdio`. Run the import
  test green.
- [ ] **Step 2:** `agent_api.mcp_answer(token, call, request, initialize)`: the token
  checked as `mcp_tool_set` does; the built server kept per (session, agent, instance,
  tool set), a new instance replacing the old entry; `mcp_server.answer` on it.
- [ ] **Step 3:** The route `("POST", "/mcp/answer")` with fields `request` (object) and
  `initialize` (object or null); a method outside `HOUSEKEEPING` → 400 naming it; tests:
  route, 400, 401 another launch, the memo reused (built once for two requests), a new
  launch rebuilt.
- [ ] **Step 4:** `make test`; commit.

### Task 4: The front's relay in server mode

**Files:**
- Modify: `src/lado/agent_client.py`, `src/lado/mcp_stdio.py`, `tests/test_agent_client.py`,
  `tests/test_mcp_stdio.py`

- [ ] **Step 1:** `agent_client.mcp_answer(token, call, request, initialize) -> list[dict]`
  over `_mcp_call("POST", "/mcp/answer", ...)`; Refused on 401; tests as for
  `mcp_tool_set`.
- [ ] **Step 2:** In `mcp_stdio`, a server-mode answer source for `Front` (chosen in
  `main` by `agent_client.mode()`): the handling thread relays each `HOUSEKEEPING` request
  in order and writes its messages with the client's id; keeps the client's `initialize`
  params; answers Unreachable/Refused/Failed with a JSON-RPC error carrying the reason;
  calls `mcp_ready` once after the first successful `tools/list`; never touches the cache.
  Tests with a fake `agent_client`: order, ids, errors, one `mcp_ready`, no cache folder.
- [ ] **Step 3:** `make test`; commit.

### Task 5: The lazy backend

**Files:**
- Modify: `src/lado/mcp_stdio.py`, `tests/test_mcp_stdio.py`

- [ ] **Step 1:** Tests: in `server` mode `Front.run` does not call `load` before a
  non-housekeeping request; on a `tools/call` it loads and opens with `record_ready`
  False, sends the kept `initialize` and `notifications/initialized` first, drops the
  SDK's `initialize` answer, passes the call; a 2026-07-28 client's call goes without a
  replay; client notifications before the load are dropped, after it passed on.
- [ ] **Step 2:** Implement: the load moves from `run`'s start to the handling thread's
  first such request in `server` mode; the default mode keeps loading at once.
- [ ] **Step 3:** `make test`; commit.

### Task 6: The bounded exit (both modes)

**Files:**
- Modify: `src/lado/mcp_stdio.py`, `tests/test_mcp_stdio.py`

- [ ] **Step 1:** `_read` at the input's end: `_out_lock.acquire(timeout=1.0)`, then the
  cache's lock as now, `die(0)` either way. The red test of Task 1 green in both modes;
  the existing input-end tests green.
- [ ] **Step 2:** `make test`; commit.

### Task 7: End to end

**Files:**
- Modify: `tests/integration/test_mcp_start.py`, `tests/smoke/test_smoke.py`

- [ ] **Step 1:** `test_mcp_start.py`: the server-mode cases (handshake and 2026-07-28
  clients list and call a tool; answers equal the default mode's for the same requests;
  a worker's tool set; `mcp_ready` once; no `mcp-cache`); remove the `xfail`s. Run
  `uv run pytest -m integration tests/integration/test_mcp_start.py` and with
  `--agent-api server`.
- [ ] **Step 2:** Smoke: a `server`-mode case of `test_a_cli_on_a_server_calls_lado_s_tools`
  (the session started with `LADO_AGENT_API=server`; the server started on demand of the
  smoke's home), asserting no `mcp-cache` folder. Runs in CI only (`make test-smoke` needs
  the real CLIs).
- [ ] **Step 3:** Measure as Task 1 Step 1 on the branch; compare; over the threshold →
  stop and ask.
- [ ] **Step 4:** Commit; push; open the pull request with the manual checklist from its
  first push (tasks.md 4.6); run it word for word on Linux in LADO's container.
- [ ] **Step 5:** Live: `make test-live-local`, four CLIs, with the human's yes and a
  limited key; cost in the build report.

### Task 8: Documents

**Files:**
- Modify: `docs/design/agent-api.md`, `docs/design/agents.md`, `docs/design/modules.md`,
  the docstrings of `mcp_stdio`, `agent_api`, `agent_client`, `agent_socket`, `mcp_server`

- [ ] **Step 1:** The route in the request checks' list and its section, the retry table
  row; the server-mode front in agents.md's MCP section and modules.md; the cache said to
  be the default mode's only.
- [ ] **Step 2:** `openspec validate mcp-front-answers-from-server --strict`; commit.

## Regression run

`make lint`; `make test`; `uv run pytest -m integration -n auto tests/integration/test_mcp_start.py`
in both modes; CI: `make test-integration` in both modes (the `AGENT_API=server` job), the
smoke cells, `ci-ok` green.

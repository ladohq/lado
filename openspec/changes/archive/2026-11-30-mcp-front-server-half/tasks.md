## 1. The time before

- [x] 1.1 The probe of D10 on the target's head before any change: the median of 20 warm
  starts to the `tools/list` answer. Check: the number and the commit in the build report.

## 2. The front loads no state

- [x] 2.1 A unit test in `tests/test_lazy_imports.py`: `import lado.mcp_stdio` loads none
  of `lado.state`, `lado.runtime`, `lado.tmux` (AC-1). Check: red first (it loads
  `lado.state` today), recorded in the build report.
- [x] 2.2 `src/lado/lado_home.py` with `path()`; `state.home_path` returns it (D5). Check:
  `tests/test_state.py`, `tests/test_uninstall.py` green unchanged.

## 3. The server half for lado mcp

- [x] 3.1 Unit tests in a new `tests/test_mcp_halves.py` (plan, Task 3) (AC-3):
  - `agent_api.mcp_refusal` gives the reasons of today's `main` (another launch, an unknown
    key with its way out) and None for the right token and for none;
  - `mcp_tool_set` gives `worker`, `supervisor`, `read-only`, `none` (no row, a
    `SchemaError`), and with a token of another launch raises `agent_client.Refused`
    without calling `state.get_agent` (a spy);
  - `mcp_ready` records `MCP_READY` with the instance once per call, nothing without an
    instance, nothing for a wrong token (no `state.add_event`);
  - each refusal is in `hooks.log` and journaled `mcp:token`, and the token's text is in
    neither.

  Check: red first (no functions), then red once more with the token check removed from
  `agent_api` (shown, recorded).
- [x] 3.2 `agent_client`: `McpCall`, `Refused`, `mcp_refusal`, `mcp_tool_set`, `mcp_ready`
  (D1). `agent_api`: the three calls (D2), and `hooks`/`providers` imported inside the hook
  functions (D6). Check: 3.1 green; `tests/test_hook_halves.py`,
  `tests/test_read_only_hooks.py`, `tests/test_agent_token.py`, `tests/test_lazy_imports.py`
  green unchanged.

## 4. The front as a client and its backend

- [x] 4.1 Unit tests in `tests/test_mcp_halves.py` (plan, Task 4):
  - with `agent_client.mcp_tool_set` replaced by a recorder giving `worker` for the
    supervisor, the front keys its cache by `worker` (AC-2);
  - `mcp_ready` goes through `agent_client.mcp_ready`, once, with the front's token;
  - a fake `McpBackend` gets the client's lines in order and `record_ready` False after the
    front recorded ready; its answers reach the client but the dropped ones; an error of
    its `run` is raised by `Front.run` (AC-4).

  Check: red first, recorded.
- [x] 4.2 `mcp_stdio`:
  - `McpStream`, `McpBackend`, `InThreadBackend` (D4);
  - `Front(…, token=None, backend=None)` and `run` through the backend;
  - `_prepare` and `_record_ready` through `agent_client` (D3);
  - `_cache_folder` by `lado_home` (D5);
  - `main` through `agent_client.mcp_refusal`;
  - no top import of `state` or `agent_token` (D7).

  Check: 2.1 and 4.1 green; `tests/test_mcp_stdio.py` and `tests/test_mcp_server.py`
  green unchanged; the size of the code diff in the build report (D12).

## 5. Across processes

- [x] 5.1 Integration tests in `tests/integration/test_mcp_start.py` (AC-5):
  - a real `lado mcp` started by `base.mcp_server(agent)`'s command and environment (the
    previous release's shape), with the agent's token in its environment, answers
    `initialize` and `tools/list` and runs `list_agents`;
  - the same without a token gives one `no agent token` line in `hooks.log`;
  - the same with a token of another launch exits before `initialize`.

  Check: the wrong-token test red with the check in `main` removed (shown once, recorded),
  then `uv run pytest -m integration -n0 tests/integration/test_mcp_start.py` green;
  `tests/integration/test_mid_turn_messages.py` and `tests/integration/test_agents.py`
  green unchanged.
- [x] 5.2 The probe of D10 on the branch (AC-6). Check: both medians in the build report
  and the pull request; more than 30 ms slower: stop and ask.

## 6. Documents and checks

- [x] 6.1 The documents (AC-7):
  - docs/design/agents.md: `lado mcp`'s front and backend, the three calls, where the token
    is checked, the way back;
  - docs/design/modules.md: `mcp_stdio.py`, `agent_client.py`, `agent_api.py`,
    `lado_home.py`;
  - AGENTS.md's Layout line for `lado_home.py`.

  Check: read against the spec; `tests/test_agents_md.py` green.
- [x] 6.2 `make lint`, `make test`, the integration tests,
  `openspec validate mcp-front-server-half --strict`, and the trial archive of the
  settings. The pull request carries the manual checklist (design doc, section 6) from its
  first push.
- [x] 6.3 `ci-ok` green, the smoke `tests/smoke/probe_mcp.py` and the tool-call smoke with
  it; `make test-live-local` for the four CLIs on the pull request's head (AC-7).
- [x] 6.4 The manual check (AC-8): on macOS by the human and on the Linux host by the
  supervisor with Kilo. Not by the developer: the human and the supervisor run it from
  the pull request's checklist before the merge.
  Done on `8f56aae7`: macOS by the human with Claude Code, Linux by the supervisor with
  Kilo on OpenRouter; both passed.

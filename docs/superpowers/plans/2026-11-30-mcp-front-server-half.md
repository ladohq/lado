# The lado mcp front as a client of the server half: implementation plan

**Goal:** `lado mcp`'s front (`mcp_stdio`) loads no LADO state.

- It checks the token, reads the tool set and records `mcp_ready` through `agent_client`,
  served by `agent_api` in the same process.
- It talks to the MCP SDK through one backend interface.
- Nothing an agent or a user sees changes, and the first `tools/list` is not slower.

**Architecture:**

- `agent_client` gets `McpCall`, `Refused` and three calls; `agent_api` serves them,
  checking the token first.
- `mcp_stdio` gets `McpStream`, `McpBackend` and `InThreadBackend` (today's load, build,
  pipes and serve).
- A leaf module `lado_home` gives `LADO_HOME`'s path without `lado.state`.

**Tech stack:** Python 3.10+ standard library, pytest, the fake agent and a real
`lado mcp` in `tests/integration/`.

**Spec:** `openspec/changes/mcp-front-server-half/` (proposal, the delta of
`mcp-front-halves`, `design.md` D1–D13) and
`docs/superpowers/specs/2026-11-30-mcp-front-server-half-design.md`.

## Global constraints

- **Imports.**
  - `mcp_stdio` imports the standard library, `lado.lado_home` and `lado.agent_client`
    only. `agent_api`, `mcp_server` and `telemetry` are imported only inside functions.
  - `agent_client` stays free of `lado.state`, `lado.runtime`, `lado.tmux`.
- **Nothing visible changes**, and every existing test stays unchanged:
  - the refusal's text (`lado mcp: the agent's token is refused: <why>`), `hooks.log`'s
    lines, the journal's places (`mcp:token`, `mcp:cache`, `mcp:stdio`);
  - the cache and its folder, the tools and the answers;
  - the argv and environment of `base.mcp_server`.
- **Signatures that stay**, for an in-place update (D8):
  - `Front(session, agent, instance, wire_in, wire_out, load=…, die=…)`;
  - `read_cache(key)`, `write_cache(key, entry)`, `tool_set(me)`, `instructions(session,
    agent)`;
  - `mcp_server.build(session, agent, instance="")`, `mcp_server.serve(server, stdin,
    stdout)`.
- **Secrets.** No token in any log, argv, artifact or test output.
- **What does not enter the change.** No schema change and no CHANGELOG line; it is a
  patch. No epic numbering, step names or `docs/epics/` links in code, docs or specs.
- **Size.** The code diff without docs and tests is about 160 lines. Over 300: stop and
  say what makes it grow.
- **Time.** The first `tools/list` more than 30 ms slower than main by the median of 20:
  stop and ask.

## Task 1: the time before (task 1.1)

1. Write the probe of `docs/superpowers/specs/2026-11-23-mcp-server-fast-start-design.md`
   into `$TMPDIR` (not the repository), with two changes:
   - 20 runs;
   - an agent token in the child's environment: `agent_token.mint(session, agent,
     instance)` of a session started in a trial `LADO_HOME`, never printed.
2. Run it with the command `[sys.executable, "-c", interpreter.LOADER, "lado.mcp_stdio"]`
   from a checkout of the target's head, after one start that warms the cache.
3. Record the median to the `tools/list` answer and the commit.

## Task 2: the front loads no state (tasks 2.1–2.2)

Files: `tests/test_lazy_imports.py`, `src/lado/lado_home.py` (new), `src/lado/state.py`.

1. Add `test_the_mcp_front_loads_no_lado_state`: `_modules_after("import lado.mcp_stdio")`
   holds none of `lado.state`, `lado.runtime`, `lado.tmux`, with a docstring that says
   why (the front reaches state only through the server half). Run
   `uv run pytest -n0 tests/test_lazy_imports.py -k mcp_front`: red. Record.
2. Add `lado_home.py`: a docstring, and `path() -> Path` that returns
   `Path(os.environ.get("LADO_HOME") or Path.home() / ".lado")`.
   `state.home_path()` returns `lado_home.path()` and keeps its docstring.
3. Run `tests/test_state.py` and `tests/test_uninstall.py` (`-n auto`): green. Commit.

## Task 3: the server half for lado mcp (tasks 3.1–3.2)

Files: `tests/test_mcp_halves.py` (new), `src/lado/agent_client.py`,
`src/lado/agent_api.py`.

1. Write the tests, with the fixtures `repo`, `fake_tmux`, `lado_home` and a session `s`
   with `supervisor` and worker `w1`, as in `tests/test_mcp_stdio.py`:
   - **`mcp_refusal`.**
     - Each agent's own token gives `None`.
     - `None` gives `None`, with one `no agent token` line.
     - w1's token for the supervisor gives `"another launch"`.
     - A token whose key file is removed gives the reason with `restart the session: lado
       stop, then lado start`.
   - **`mcp_tool_set`.**
     - It gives `supervisor` and `worker` for their rows.
     - It gives `none` for an agent without a row.
     - It gives `none` when `state.get_agent` raises `state.SchemaError` (monkeypatched).
   - **`mcp_tool_set` with a token of another launch.**
     - It raises `agent_client.Refused("another launch")`.
     - A spy on `state.get_agent` records no call.
     - `hooks.log` has `mcp s/supervisor: agent token refused: another launch`.
     - `errors.jsonl` has `mcp:token`.
     - Neither file holds the token's text.
   - **`mcp_ready`.**
     - It records one `MCP_READY` event with the instance.
     - With `instance=""` it records nothing.
     - With a wrong token it records nothing, and a spy on `state.add_event` records no
       call.
     - With `state.add_event` raising `SchemaError` it does not raise.

   Run: red (no functions). Record.
2. In `agent_client`, add `McpCall`, `Refused` and the three calls, each a lazy `from lado
   import agent_api` and the same call there (D1).
3. In `agent_api`:
   - Add the three calls (D2). The env for `agent_token.refusal` is `{TOKEN_VARIABLE:
     token}` when there is a token, else `{}`.
   - Move `hooks` and `providers` from the top into the functions that use them (D6).
   - Import `mcp_stdio` at the top for `tool_set`.
4. Run Task 3's tests: green.
5. Remove the `refusal` call from `mcp_tool_set` and from `mcp_ready` for a moment, run
   the wrong-token tests (red), put it back. Record.
6. Run `tests/test_hook_halves.py`, `tests/test_read_only_hooks.py`,
   `tests/test_agent_token.py`, `tests/test_error_journal.py` and `tests/test_runtime.py`
   (`-n auto`): green. Commit.

## Task 4: the front as a client and its backend (tasks 4.1–4.2)

Files: `tests/test_mcp_halves.py`, `src/lado/mcp_stdio.py`.

1. Write the tests, driving a `Front` over two pipes as `tests/test_mcp_stdio.py`'s
   `_Client` does. Write a small client of its own in this file, so as not to change that
   file.
   - **The tool set from the server half.**
     - Replace `agent_client.mcp_tool_set` by a recorder that returns `"worker"` for the
       supervisor.
     - The cache entry the front reads and writes is
       `mcp_stdio.cache_key("worker")`'s.
     - The recorder got the front's token and `McpCall("s", "supervisor", "abc")`.
   - **`mcp_ready` through the call.**
     - Replace `agent_client.mcp_ready` by a recorder.
     - On a warm cache, two `tools/list` before the SDK is up give one call.
     - The fake backend's `open` gets `record_ready=False`.
   - **A fake backend.**
     - Its `load` waits on an event. Its `open` gives a stream whose `send_line` collects
       lines and whose `recv_line` gives the lines a test puts.
     - On a cold start the backend gets `initialize`, `notifications/initialized` and
       `tools/list` in order, and the client gets the backend's two answers.
     - On a warm start the backend's answer to the front's `lado-check-1` does not reach
       the client.
     - A `run` that raises `RuntimeError` makes `Front.run` raise it.

   Run: red. Record.
2. Change `mcp_stdio` (D3, D4, D5, D7):
   - Imports: drop `state` and `agent_token`; add `lado_home` and `agent_client`. Annotate
     `tool_set(me: "state.Agent | None")` under `TYPE_CHECKING`.
   - `_cache_folder()` is `lado_home.path() / "mcp-cache"`.
   - Add `McpStream`, `McpBackend` and `InThreadBackend(load)`, with today's pipe code moved
     into it:
     - `open` builds with `instance if record_ready else ""`;
     - `send_line(None)` closes the pipe;
     - `recv_line` is the pipe's `readline`;
     - `run` is `serve`.
   - `Front.__init__(…, load=_load_server, die=_die, *, token=None, backend=None)`.
   - `Front.run` as D4.
   - `_feed` sends by `stream.send_line`, `None` last. A `BrokenPipeError` ends it as
     today.
   - `_write` reads `stream.recv_line` until `b""`.
   - `_prepare` calls `agent_client.mcp_tool_set(self._token, self._call)` in place of
     `state.get_agent` and `tool_set`.
   - `_record_ready` calls `agent_client.mcp_ready(self._token, self._call)` when there is
     an instance and the front has not recorded ready yet.
   - `main` builds the call and checks the token:

     ```python
     token = os.environ.get(agent_client.TOKEN_VARIABLE)
     call = agent_client.McpCall(session, agent, instance)
     if (why := agent_client.mcp_refusal(token, call)) is not None:
         raise SystemExit(f"lado mcp: the agent's token is refused: {why}")
     ```

     Then it runs `Front(session, agent, instance, wire_in, wire_out, token=token).run()`.
3. Run Task 2's and Task 4's tests, `tests/test_mcp_stdio.py`, `tests/test_mcp_server.py`
   and `tests/test_lazy_imports.py`: green, the last three unchanged.
4. Count the code diff (`git diff --stat` without `tests/` and docs): about 160 lines.
   Commit.

## Task 5: across processes (tasks 5.1–5.2)

Files: `tests/integration/test_mcp_start.py`.

1. Add the tests, with the file's fixtures and helpers. Start a real `lado mcp` from
   `base.mcp_server(agent)`: its `command`, and its `env` over the test's environment.
   - **With a token.** Put the agent's token in `LADO_AGENT_TOKEN`, as the CLI's
     environment has it. `initialize`, `tools/list` and `tools/call` `list_agents` are
     answered, and `hooks.log` has no `token` line.
   - **Without a token.** The same answers, and exactly one `no agent token` line for the
     agent.
   - **With w1's token for the supervisor.** The process exits non-zero before it answers
     `initialize`. Its stderr ends with `lado mcp: the agent's token is refused: another
     launch`, and the token's text is in no output.
2. Run `uv run pytest -m integration -n0 tests/integration/test_mcp_start.py`: green.
3. Remove the check in `main` for a moment and show the wrong-token test red. Put it back
   and record.
4. Run `uv run pytest -m integration -n auto tests/integration/test_mcp_start.py
   tests/integration/test_mid_turn_messages.py tests/integration/test_agents.py`: green.
   Commit.
5. Run the probe of Task 1 on the branch, in the same way. Record both medians. More than
   30 ms slower: stop and ask.

## Task 6: documents and checks (tasks 6.1–6.4)

Files: docs/design/agents.md, docs/design/modules.md, AGENTS.md.

1. **docs/design/agents.md** (the `lado mcp` paragraph, near "The server's process is
   `lado.mcp_stdio`", and the token paragraph): say
   - that the front reaches state through the server half's three calls;
   - that the token is checked by the server half before any read, at the start and on
     each call;
   - the backend interface and its one implementation;
   - that the argv and environment are unchanged and the way back is the usual one.
2. **docs/design/modules.md**:
   - `mcp_stdio.py`: the imports, `main` through `agent_client`, the backend;
   - `agent_client.py` and `agent_api.py`: the `mcp_*` calls, and `agent_api`'s lazy
     `hooks`/`providers`;
   - a new entry for `lado_home.py`.
3. **AGENTS.md's Layout**: add `lado_home.py` to an existing line (`state.py`'s), so the
   file stays under 200 lines. Run `tests/test_agents_md.py`.
4. Run `make lint`, `make test`, and the integration files of Task 5.
5. Run `openspec validate mcp-front-server-half --strict` and the trial archive of the
   settings' Checks.
6. Open the pull request with the manual checklist of the design doc, section 6, and the
   two medians.
7. Wait for `ci-ok`, with the smoke. Then run `make test-live-local` for the four CLIs on
   the pull request's head.
8. The manual check is the human's and the supervisor's, before the merge.

## Regression run

Before the pull request:

- `make lint` and `make test` (`-n auto`);
- `uv run pytest -m integration -n auto tests/integration/test_mcp_start.py
  tests/integration/test_mid_turn_messages.py tests/integration/test_agents.py
  tests/integration/test_read_only.py`;
- the openspec checks.

CI runs the whole of `make check` and the smoke. `make test-live-local` covers the real
CLIs end to end.

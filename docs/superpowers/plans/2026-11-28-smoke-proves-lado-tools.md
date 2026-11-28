# The smoke proves each CLI's hooks and LADO's tools: Implementation Plan

**Goal:** for each of the four real CLIs the smoke fails when a LADO tool the CLI calls through
`lado mcp` is not offered, not made, answers with an error or writes nothing; Kilo and OpenCode
get the tool turn they lack; each smoke cell's log names each test's time.

**Architecture:** the three scripted fakes of `tests/fake_endpoint.py` (`Anthropic`,
`Responses`, the new `ChatCompletions`) share one script, shell → `list_agents` →
`send_message` to the human → end, asked only for offered tools, and keep each tool result;
one check in `tests/smoke/test_smoke.py`, `check_lado_tools`, reads them and LADO's database.

**Tech Stack:** Python 3.10+ standard library (the fakes), pytest (`-n auto` unit, `-m smoke`).

**Spec:** `openspec/changes/smoke-proves-lado-tools/` (proposal, delta of
`continuous-integration`, `design.md` D1–D7) and
`docs/superpowers/specs/2026-11-28-smoke-proves-lado-tools-design.md` (the review, AC-1…AC-7).

## Global Constraints

- `tests/fake_endpoint.py` stays standard library only (the container tests run it with the
  image's Python under `-I`).
- No change under `src/`: the breaks of D7 live only in a local working copy, never committed.
- No CLI's name in a new test's function name: `-k <provider>` picks a case by its parameter.
- Each new or changed smoke test at most 60 s on its own line of `--durations` (Linux and
  macOS cells), else the build report says what waits and the human is asked.
- No CHANGELOG line, no version bump: nothing users see changes.
- No step numbers of the epic, nor `docs/epics/`, in code, docs or specs.
- Run one smoke test locally with `uv run pytest -m smoke -n0 -v -k "<cli> and <test>"` (all of a
  CLI: `make test-smoke PROVIDER=<cli>`); the CLIs are installed in LADO's container at their pins.

## Review Focus

- A request with `tools` but none of LADO's (an MCP server that failed to start): the fake
  must answer the text `done`, so the test fails on its wait, never ask for an absent tool.
- A tool result whose content is a list of text blocks rather than a string (Claude Code, and
  `@ai-sdk/openai-compatible` may send either): `tool_result` joins the texts.
- OpenCode's title request (no `tools`) arriving between the turn's requests: it gets text and
  does not move the script.
- `send_message`'s summary checked by LADO (one line, at most 200 characters): `WROTE` is a
  short ASCII word.
- The probe of `model_settings.add_server` posting a body with no model to
  `/v1/chat/completions`: `ChatCompletions` answers OPENAI 400 so the server is taken for a
  chat-completions server, as `Responses` does for its API.

---

### Task 1: One scripted LADO step in `Anthropic` and `Responses`, tool results kept

**Files:**
- Modify: `tests/fake_endpoint.py` (constants after `RUN_MCP`; `Anthropic.turn`,
  `Anthropic.tool_results`; `Responses.turn`; the module docstring)
- Test: `tests/test_fake_endpoint.py`

**Interfaces:**
- Produces: `WROTE = "SMOKE-WROTE"`, `LADO_WRITE = "send_message"`,
  `SEND_CALL = "toolu_smoke_send"`; `_lado_step(results: list[str]) -> tuple[str, str, dict] | None`
  (call id, LADO tool's bare name, arguments); `Anthropic.tool_result(call: str) ->
  tuple[str, bool] | None`, `Responses.tool_result(call: str) -> tuple[str, bool] | None`.

- [ ] **Step 1: Write the failing tests** in `tests/test_fake_endpoint.py`:

```python
def test_the_responses_script_writes_after_it_reads(responses):
    tools = [
        {
            "type": "namespace",
            "name": "mcp__lado",
            "tools": [{"name": "list_agents"}, {"name": "send_message"}],
        }
    ]
    first = {"model": "m1", "tools": tools, "input": [_said(endpoints.RUN_TOOLS)]}
    read = {"type": "function_call_output", "call_id": endpoints.MCP_CALL, "output": "[]"}
    [send], _ = _items(_post(responses, {**first, "input": [read]}))
    assert (send["name"], send["namespace"]) == ("send_message", "mcp__lado")
    assert json.loads(send["arguments"]) == {"to": "human", "summary": endpoints.WROTE}
    sent = {**read, "call_id": endpoints.SEND_CALL, "output": "delivered"}
    [text], _ = _items(_post(responses, {**first, "input": [sent]}))
    assert text["type"] == "message"
    assert responses.tool_result(endpoints.MCP_CALL) == ("[]", False)
    assert responses.tool_result(endpoints.SEND_CALL) == ("delivered", False)


def test_the_responses_script_asks_no_tool_it_was_not_offered(responses):
    first = {"model": "m1", "tools": [], "input": [_said(endpoints.RUN_TOOLS)]}
    done = {"type": "function_call_output", "call_id": endpoints.SHELL_CALL, "output": "ok"}
    [text], _ = _items(_post(responses, {**first, "input": [done]}))
    assert text["type"] == "message"
```

and, for `Anthropic`, a helper `_messages(server, body)` posting to `/v1/messages` with
`x-api-key: k` and reading the stream's `content_block_start` blocks, then:

```python
def test_the_anthropic_script_asks_lado_s_tools_only_when_offered(anthropic):
    said = {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": endpoints.SHELL_CALL, "content": "ok"}],
    }
    bare = {"model": "m1", "max_tokens": 10, "tools": [{"name": "Bash"}], "messages": [said]}
    assert [b["type"] for b in _messages(anthropic, bare)] == ["text"]
    offered = [{"name": "Bash"}, {"name": endpoints.MCP_TOOL}, {"name": "mcp__lado__send_message"}]
    [call] = _messages(anthropic, {**bare, "tools": offered})
    assert (call["name"], call["id"]) == (endpoints.MCP_TOOL, endpoints.MCP_CALL)
    result = {
        "type": "tool_result",
        "tool_use_id": endpoints.MCP_CALL,
        "is_error": True,
        "content": [{"type": "text", "text": "No such tool"}],
    }
    [send] = _messages(
        anthropic, {**bare, "tools": offered, "messages": [{"role": "user", "content": [result]}]}
    )
    assert send["name"] == "mcp__lado__send_message"
    assert anthropic.tool_result(endpoints.MCP_CALL) == ("No such tool", True)
```

(`anthropic` fixture: `endpoints.Anthropic("m1", tmp_path / "ran", "k")`.)

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_fake_endpoint.py -n0 -v`
Expected: the new tests FAIL (`AttributeError: ... WROTE` / `tool_result`).

- [ ] **Step 3: Implement.** In `tests/fake_endpoint.py`, after `RUN_MCP`:

```python
WROTE = "SMOKE-WROTE"  # the summary of the scripted message to the human
LADO_WRITE = "send_message"
SEND_CALL = "toolu_smoke_send"


def _lado_step(results: list[str]) -> tuple[str, str, dict] | None:
    """The LADO tool the script calls after the newest results: list_agents after the shell,
    send_message after list_agents, none after send_message or with no such result."""
    if SEND_CALL in results:
        return None
    if MCP_CALL in results:
        return SEND_CALL, LADO_WRITE, {"to": "human", "summary": WROTE}
    if SHELL_CALL in results:
        return MCP_CALL, "list_agents", {}
    return None
```

`Anthropic.turn`, in place of its two MCP branches (keep the compaction and `reads` branches
before, the `RUN_TOOLS` shell branch and the text after):

```python
        offered = {tool.get("name") for tool in request.get("tools") or []}
        step = _lado_step(results or ([SHELL_CALL] if RUN_MCP in json.dumps(latest) else []))
        if step is not None:
            call, tool, arguments = step
            name = f"mcp__lado__{tool}"
            if name not in offered:  # an MCP server that is not there: the test's wait fails
                return [_text("done")], "end_turn"
            return [_tool_use(call, name, arguments)], "tool_use"
```

`Anthropic.tool_result(call)`: the newest `tool_result` block with `tool_use_id == call` among
the requests' `_latest` messages; its `content` as is when a string, else the `text` of its
blocks joined by `\n`; with `bool(block.get("is_error"))`. `Responses.turn`: in place of the
`function_call_output` branch,

```python
        if latest.get("type") == "function_call_output":
            step = _lado_step([latest.get("call_id", "")])
            if step is None:
                return [_output_text("done")]
            call, tool, arguments = step
            namespace = _namespace_of(request, tool)
            if not namespace:
                return [_output_text("done")]
            return [_function_call(call, tool, arguments, namespace)]
```

`Responses.tool_result(call)`: the newest `function_call_output` input item with that
`call_id`; `output` as is when a string, else the `text` of its items joined; `False`.
The module docstring names the script once for the three fakes.

- [ ] **Step 4: Run the file to see it pass**

Run: `uv run pytest tests/test_fake_endpoint.py -n0 -v`
Expected: all PASS, `test_the_script_runs_the_shell_then_lado_s_tool_then_ends` included (its
last post, the `list_agents` result without `send_message` offered, now ends in text as before).

- [ ] **Step 5: Commit**

```bash
git add tests/fake_endpoint.py tests/test_fake_endpoint.py
git commit -m "The smoke's fakes write after they read and ask only offered LADO tools (LAD-322)"
```

### Task 2: `ChatCompletions`, the scripted fake for Kilo and OpenCode

**Files:**
- Modify: `tests/fake_endpoint.py` (a class after `Responses`; the docstring)
- Test: `tests/test_fake_endpoint.py`

**Interfaces:**
- Consumes: `_lado_step`, `SHELL_CALL`, `RUN_TOOLS`, `RUN_MCP`, `OPENAI_401`, `RETRY_SOON`,
  `CONTEXT` (Task 1).
- Produces: `ChatCompletions(model: str, marker: Path, key: str | None = None)` with
  `requests: list[tuple[str, dict[str, str], bytes]]`, `marker`, `url`, `refusal`,
  `tool_result(call) -> tuple[str, bool] | None`, `close()`; `CHAT_SHELL = "bash"`.

- [ ] **Step 1: Write the failing tests:**

```python
@pytest.fixture
def chat(tmp_path):
    server = endpoints.ChatCompletions("m1", tmp_path / "ran", "k")
    yield server
    server.close()


def _chat(server, body, key="k"):
    request = urllib.request.Request(
        f"{server.url}/v1/chat/completions",
        json.dumps(body).encode(),
        {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    stream = urllib.request.urlopen(request, timeout=5).read().decode()
    lines = [line[6:] for line in stream.splitlines() if line.startswith("data: ")]
    assert lines[-1] == "[DONE]"
    chunks = [json.loads(line) for line in lines[:-1]]
    deltas = [c["choices"][0]["delta"] for c in chunks if c["choices"]]
    finish = [c["choices"][0]["finish_reason"] for c in chunks if c["choices"]][-1]
    return deltas, finish


def _function(name):
    return {"type": "function", "function": {"name": name, "parameters": {}}}


def test_the_probe_sees_chat_completions(chat):
    found = model_servers.probe(chat.url, "k")
    assert base.CHAT_COMPLETIONS in found.apis and found.models == ("m1",)


def test_the_chat_script_runs_the_shell_then_reads_then_writes(chat):
    tools = [_function("bash"), _function("lado_list_agents"), _function("lado_send_message")]
    said = {"role": "user", "content": endpoints.RUN_TOOLS}
    deltas, finish = _chat(
        chat, {"model": "m1", "stream": True, "tools": tools, "messages": [said]}
    )
    [shell] = [d["tool_calls"][0] for d in deltas if d.get("tool_calls")]
    assert (shell["id"], shell["function"]["name"], finish) == (
        endpoints.SHELL_CALL,
        "bash",
        "tool_calls",
    )
    assert str(chat.marker) in json.loads(shell["function"]["arguments"])["command"]
    ran = {"role": "tool", "tool_call_id": endpoints.SHELL_CALL, "content": ""}
    deltas, _ = _chat(chat, {"model": "m1", "tools": tools, "messages": [said, ran]})
    [read] = [d["tool_calls"][0] for d in deltas if d.get("tool_calls")]
    assert read["function"]["name"] == "lado_list_agents"
    answer = {
        "role": "tool",
        "tool_call_id": endpoints.MCP_CALL,
        "content": [{"type": "text", "text": "[]"}],
    }
    deltas, _ = _chat(chat, {"model": "m1", "tools": tools, "messages": [said, answer]})
    [send] = [d["tool_calls"][0] for d in deltas if d.get("tool_calls")]
    assert send["function"]["name"] == "lado_send_message"
    assert chat.tool_result(endpoints.MCP_CALL) == ("[]", False)


def test_the_chat_script_answers_text_with_no_tools_or_lado_s_missing(chat):
    title = {"model": "m1", "messages": [{"role": "user", "content": "Generate a title"}]}
    deltas, finish = _chat(chat, title)
    assert finish == "stop" and deltas[0]["content"] == "done"
    ran = {"role": "tool", "tool_call_id": endpoints.SHELL_CALL, "content": ""}
    bare = {"model": "m1", "tools": [_function("bash")], "messages": [ran]}
    assert _chat(chat, bare)[1] == "stop"


def test_the_chat_fake_refuses_a_wrong_key_and_a_body_with_no_model(chat):
    for body, key, code in (({"model": "m1"}, "other", 401), ({}, "k", 400)):
        with pytest.raises(urllib.error.HTTPError) as refused:
            _chat(chat, body, key)
        assert refused.value.code == code
```

(If `base.CHAT_COMPLETIONS` is named otherwise in `lado.providers.base`, use the name the
probe's own tests in `tests/test_model_servers.py` use for chat completions.)

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_fake_endpoint.py -n0 -v -k chat`
Expected: FAIL, `AttributeError: module 'fake_endpoint' has no attribute 'ChatCompletions'`.

- [ ] **Step 3: Implement** `ChatCompletions` in the shape of `Responses`: the same `Handler`
(`json`, key check, `GET /v1/models` → `{"object": "list", "data": [{"id": model, "object":
"model", "context_length": CONTEXT}]}`, a body with no `model` → 400
`{"error": {"message": "missing model", "type": "invalid_request_error"}}`, `refusal` with
`RETRY_SOON`, anything else 404); `POST /v1/chat/completions` streams `self.turn(request)`:

```python
CHAT_SHELL = "bash"  # Kilo's and OpenCode's shell tool (Kilo 7.8.8, OpenCode 1.18.35)


def _chunk(model: str, choices: list[dict], usage: dict | None = None) -> dict:
    chunk = {"id": "chatcmpl-smoke", "object": "chat.completion.chunk", "created": 0}
    chunk |= {"model": model, "choices": choices}
    return {**chunk, "usage": usage} if usage else chunk


def _chat_call(call: str, name: str, arguments: dict) -> dict:
    function = {"name": name, "arguments": json.dumps(arguments)}
    return {
        "role": "assistant",
        "tool_calls": [{"index": 0, "id": call, "type": "function", "function": function}],
    }
```

the stream: `data: <chunk with the delta, finish_reason None>`, `data: <chunk with an empty
delta and the finish_reason>`, `data: <usage chunk, choices []>`, `data: [DONE]`, each followed
by a blank line, `Content-Type: text/event-stream`. `turn(request) -> tuple[dict, str]` (the
delta and the finish reason):

```python
    def turn(self, request: dict) -> tuple[dict, str]:
        messages = request.get("messages") or []
        latest = messages[-1] if messages else {}
        offered = [(t.get("function") or {}).get("name", "") for t in request.get("tools") or []]
        done = ({"role": "assistant", "content": "done"}, "stop")
        if not offered:  # a title, or a CLI with no tools
            return done
        results = [latest.get("tool_call_id", "")] if latest.get("role") == "tool" else []
        if not results and RUN_MCP in json.dumps(latest):
            results = [SHELL_CALL]
        step = _lado_step(results)
        if step is not None:
            call, tool, arguments = step
            names = [n for n in offered if n.endswith(f"_{tool}")]  # `lado_list_agents`
            return (_chat_call(call, names[0], arguments), "tool_calls") if names else done
        if not results and CHAT_SHELL in offered and RUN_TOOLS in json.dumps(latest):
            command = {"command": f"touch '{self.marker}'", "description": "the smoke's marker"}
            return _chat_call(SHELL_CALL, CHAT_SHELL, command), "tool_calls"
        return done
```

`tool_result(call)`: the newest `tool` message with that `tool_call_id` in the requests'
`messages`; `content` as is when a string, else the `text` of its parts joined; `False`.

- [ ] **Step 4: Run the file to see it pass**

Run: `uv run pytest tests/test_fake_endpoint.py -n0 -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/fake_endpoint.py tests/test_fake_endpoint.py
git commit -m "A scripted chat completions fake for the smoke of Kilo and OpenCode (LAD-322)"
```

### Task 3: `check_lado_tools` and the tool tests of the four CLIs

**Files:**
- Modify: `tests/smoke/test_smoke.py` (`turn_with_tools`; `test_auto_mode_...`;
  `test_codex_runs_on_a_server_...`; a new check and test near `turn_with_tools`)

**Interfaces:**
- Consumes: `tool_result`, `MCP_CALL`, `WROTE`, `RUN_TOOLS`, `ChatCompletions` (Tasks 1, 2).
- Produces: `check_lado_tools(server) -> None`.

- [ ] **Step 1: Write the check and the new test**

```python
def check_lado_tools(server) -> None:
    """The agent's LADO tools ran through `lado mcp` and did their work: list_agents answered
    with the agents, no error, and send_message left the supervisor's message to the human."""
    answer = lambda: server.tool_result(endpoints.MCP_CALL)  # noqa: E731
    wait_for(answer, "list_agents' answer", 120)
    text, is_error = answer()
    print(f"list_agents answered {text[:300]!r}")
    assert not is_error and "supervisor" in text and "status_since" in text, text

    def wrote():
        said = [(m.sender, m.recipient, m.summary) for m in state.list_messages(SESSION)]
        return ("supervisor", state.HUMAN, endpoints.WROTE) in said

    wait_for(wrote, "the supervisor's message to the human", 120)


CHAT_KEY = "smoke-chat-server-key"
CHAT_MODEL = "smoke-chat"


@pytest.mark.parametrize("smoke_provider", ["kilo", "opencode"], indirect=True)
def test_a_cli_on_a_server_calls_lado_s_tools(smoke_repo, smoke_provider, tmp_path, monkeypatch):
    """A turn on a saved chat-completions server: the shell, then LADO's list_agents and
    send_message through `lado mcp`, with the server's key."""
    provider = smoke_provider
    monkeypatch.setitem(providers._PROVIDERS, provider, CLASSES[provider]())
    server = endpoints.ChatCompletions(CHAT_MODEL, tmp_path / "shell-ran", CHAT_KEY)
    try:
        model_settings.add_server("Чат", server.url, CHAT_KEY, warn=print, note=print)
        state.add_model("Чатовая", provider, CHAT_MODEL, state.model_server("Чат").id)
        runtime.start_session(
            str(smoke_repo), SESSION, "bypassPermissions", provider, model="Чатовая"
        )
        idle = answering(provider, "supervisor", lambda: status(SESSION, "supervisor") == "idle")
        wait_for(idle, "the supervisor to be idle after its session start", 120)
        runtime.write_as_human(SESSION, endpoints.RUN_TOOLS)
        wait_for(server.marker.exists, "the shell tool to run", 120)
        check_lado_tools(server)
        turns = [h for p, h, b in server.requests if p == "/v1/chat/completions" and b]
        assert turns and {h.get("authorization") for h in turns} == {f"Bearer {CHAT_KEY}"}
    finally:
        runtime.stop_session(SESSION)
        server.close()
```

- [ ] **Step 2: Use the check in the existing tool tests.** `turn_with_tools`: after the
marker wait, `check_lado_tools(server)` in place of the `called` wait; keep the idle wait.
`test_auto_mode_...`: `check_lado_tools(claude_server)` in place of the `called` wait; keep
the screen and `last` checks. `test_codex_runs_on_a_server_...`: the same in place of its
`called` wait. Docstrings of those three say "LADO's tools" (read and write).

- [ ] **Step 3: Run the smoke of each CLI locally**

Run, one at a time (`make test-smoke` takes no `PYTEST_ARGS`, so pytest directly):
`uv run pytest -m smoke -n0 -v --durations=0 -k "kilo and lado_s_tools"`, the same for
`opencode`; `uv run pytest -m smoke -n0 -v --durations=0 -k "claude and (lado_s_tools or server)"`;
`uv run pytest -m smoke -n0 -v --durations=0 -k "codex and tools_and_no_login"`.
Expected: PASS; each test's call line at most 60 s.

- [ ] **Step 4: Show each check red on a broken path (D7), never committed.** For each CLI's
tool test: (a) in `src/lado/mcp_server.py`, make `list_agents` raise
`RuntimeError("smoke break")` first → run → expected FAIL at `assert not is_error and
"supervisor" in text ...` (or `list_agents' answer` timing out when the CLI drops the call);
undo. (b) make `send_message` return its success text before it queues → expected FAIL
waiting for "the supervisor's message to the human"; undo. (c) once, for Claude: take the
`if name not in offered` guard out of `Anthropic.turn` and rename the MCP server in the
agent's settings so the tool is absent → expected FAIL at the `is_error` assert; undo. Run
green again after each undo. `git status` shows no change under `src/` at the end. Write each
break, the command and the red line into `build-report`.

- [ ] **Step 5: Commit**

```bash
git add tests/smoke/test_smoke.py
git commit -m "The smoke reads LADO's tool answers and the message they write, for all four CLIs (LAD-322)"
```

### Task 4: Durations in the smoke cell's log, docs

**Files:**
- Modify: `scripts/smoke_ci.py` (`run`; the docstring's command), `tests/test_smoke_ci.py`
  (lines with `uv run pytest -m smoke -n 3 --dist worksteal -v -k ...`), `docs/testing.md`
  (the smoke section and the cell's command)

- [ ] **Step 1: Change the expected command lines** in `tests/test_smoke_ci.py` to
`uv run pytest -m smoke -n 3 --dist worksteal -v --durations=0 -k <provider>`.

- [ ] **Step 2: Run to see them fail**

Run: `uv run pytest tests/test_smoke_ci.py -n0 -v`
Expected: the three run-command tests FAIL.

- [ ] **Step 3: Implement.** `scripts/smoke_ci.py` `run`: `tests += ["-v", "--durations=0",
"-k", provider]`; the docstring names the command so. `docs/testing.md`: the cell's command;
in the smoke section, what each CLI's smoke proves of the two paths (hooks: session start or
first input, delivery, turn end; tools: `mcp_ready`, then on a saved server of its API the
scripted turn shell → `list_agents` → `send_message` checked by `check_lado_tools`), the
three scripted fakes (`Anthropic`, `Responses`, `ChatCompletions`) with one script, and that a
LADO step is asked only when offered.

- [ ] **Step 4: Run**

Run: `uv run pytest tests/test_smoke_ci.py tests/test_ci_workflow.py -n0 -v`, then `make lint`
and `make test`.
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/smoke_ci.py tests/test_smoke_ci.py docs/testing.md
git commit -m "Each smoke cell's log names each test's own time (LAD-322)"
```

### Task 5: CI, the 60 s check and the review document

- [ ] **Step 1:** push, open the pull request with the check instructions (branch, folder,
`env | grep LADO_` and `unset` of what is left, `make test-smoke PROVIDER=<cli>` and what a
pass looks like); wait for CI: the eight smoke cells green with no skip.
- [ ] **Step 2:** from each cell's log (`smoke-<os>-<provider>`), the durations of every new
or changed test on Linux and macOS into `build-report`; over 60 s: what it waits for, and ask
the human through the supervisor.
- [ ] **Step 3:** update the run's artifact `smoke-review` with the red/green results of
Task 3, Step 4, and attach it to LAD-322 (the task's check asks for it).

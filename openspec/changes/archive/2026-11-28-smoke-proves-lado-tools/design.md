## Context

The smoke (`tests/smoke/`) runs each real CLI against fakes of its model API in
`tests/fake_endpoint.py`: `Endpoint` (401 to everything), `Anthropic` (Claude Code) and
`Responses` (Codex), the last two with a scripted turn: a shell call, then LADO's
`list_agents`. Kilo and OpenCode speak OpenAI's chat completions through
`@ai-sdk/openai-compatible`; their smoke uses `Endpoint` or `fake_model_server.Server`, which
never answer with a tool call. The review of every test is in the design doc
(`docs/superpowers/specs/2026-11-28-smoke-proves-lado-tools-design.md`, §2).

Checked by hand before this design (2026-11-28, in LADO's container): a throwaway
standard-library server streaming `chat.completion.chunk` events with one `tool_calls` delta
and `finish_reason: "tool_calls"`, then `data: [DONE]`; `kilo run` (7.8.8) and `opencode run`
(1.18.35, stdin from `/dev/null`) with a global config of one `@ai-sdk/openai-compatible`
provider at it both ran the `bash` call and sent its result back as a message of role `tool`
with the call's `tool_call_id`, then ended on the text answer. OpenCode also asks for a
conversation title in a request with no `tools`.

## Goals / Non-Goals

Goals: for each of the four CLIs the smoke fails when the CLI's call of a LADO tool through
`lado mcp` is not offered, not made, answers with an error or writes nothing; a smoke cell's
log names each test's time.

Non-goals: live tests; product code; the integration tests' endpoint; a permission wait in
the smoke (proposal, Out of scope).

## Decisions

- D1. A third scripted fake, `fake_endpoint.ChatCompletions(model, marker, key=None)`, beside
  `Anthropic` and `Responses` and in their shape: `requests`, `marker`, `url`, `close()`;
  `GET /v1/models` lists `model`; `POST /v1/chat/completions` streams the turn as
  server-sent `chat.completion.chunk` events (a delta with `content` or with one
  `tool_calls` entry, then a chunk with the `finish_reason`, then a usage chunk with no
  choices, then `data: [DONE]`); with `key`, a request without `Authorization: Bearer <key>`
  gets OPENAI_401. Standard library only, as the rest of the module (the container tests run
  it as a script). Why: the same shape as the two others, so a test reads alike for all four
  CLIs; the hand check above shows both CLIs take it without a product change.
- D2. One script for the three fakes, decided by the newest message: the marker
  `RUN_TOOLS` → the shell call (Claude `Bash`, Codex `exec_command`, Kilo/OpenCode `bash`);
  the shell's result → `list_agents`; `list_agents`'s result → `send_message` with
  `{"to": "human", "summary": WROTE}` (`WROTE = "SMOKE-WROTE"`); its result → the text
  `done`. `RUN_MCP` starts at `list_agents`. A LADO step is asked only when the request
  offers that tool: Claude `mcp__lado__<tool>`, Codex `<tool>` in the request's namespace
  that holds it, Kilo/OpenCode the offered function whose name ends with `_<tool>` (both
  name an MCP tool `<server>_<tool>`, `lado_list_agents`). Not offered: the text `done`, so
  the test's wait for the result fails. A request with no `tools` (a title) gets text. Why:
  today `Anthropic` asks for `list_agents` after the shell whether offered or not, so "No
  such tool" passes; the write after the read catches a write the new seam loses, which a
  read alone would not.
- D3. Each fake keeps every tool result it got: `tool_result(call_id) -> (text, is_error)`
  or None. Anthropic: the `tool_result` block's `content` (a string, or the text of its text
  blocks) and `is_error`; Responses: `function_call_output.output` (a string, or the text of
  its items), `is_error` False (the API has no flag); chat completions: the `tool` message's
  `content`, False. `tool_results()` (the ids) stays for the tests that use it. Why: the
  check must read what LADO answered, not only that something came back.
- D4. One check in `tests/smoke/test_smoke.py`, `check_lado_tools(server, session=SESSION)`:
  the result of `list_agents` is there, not an error, and its text holds `supervisor` and
  `status_since` (a field only `list_agents`'s answer has, so no error text passes); then
  `state.list_messages(session)` holds a message from `supervisor` to `human` with the
  summary `WROTE`. The waits use the existing `wait_for` with 120 s. Why: one source of the
  rule for all four CLIs.
- D5. Where the check runs: `test_auto_mode_of_the_human_leaves_a_claude_agent_on_a_server_lado_s_tools`
  (Claude Code, `RUN_MCP`), `test_codex_runs_on_a_server_with_its_tools_and_no_login`
  (Codex), `turn_with_tools` (Claude's server tests), and a new
  `test_a_cli_on_a_server_calls_lado_s_tools` parametrized `["kilo", "opencode"]` (no CLI's
  name in the test's own name: `-k <provider>` of a CI cell picks its case by the parameter).
  The new test saves a model server at a `ChatCompletions` fake with a key and a model of it
  (`model_settings.add_server`, `state.add_model`), starts a session on that model in
  `bypassPermissions` with the CLI itself (`CLASSES[provider]()`, not the smoke's
  `--model`), waits for the supervisor idle, writes `RUN_TOOLS` as the human, waits for the
  marker and runs `check_lado_tools`, checks every model request carried the server's key,
  and stops the session. Why: the path a user takes (a saved server), as for Claude Code and
  Codex.
- D6. `scripts/smoke_ci.py run`'s pytest command gains `--durations=0` after `-v`;
  `tests/test_smoke_ci.py`'s expected command lines and `docs/testing.md` follow. Why: the
  time limit of a smoke test (60 s each, new or changed) is read from the test's own line,
  not the cell's time, which varies by up to half on the same code.
- D7. Each check is shown able to fail before it is trusted: the developer breaks the path
  on purpose in a local working copy (never committed), runs the test alone (`uv run pytest
  -m smoke -n0 -v -k "<cli> and <test>"`), sees it red, undoes the break and sees it green; the
  build report names each break. The breaks: `list_agents` raising inside
  `lado.mcp_server` (an error answer); `send_message` returning before it queues (no
  write); the scripted LADO step asked without the tool offered (the D2 guard taken out of
  the fake). The CLIs are installed in LADO's container at their pins (Claude Code 2.1.295,
  Codex 0.162.0, OpenCode 1.18.35, Kilo 7.8.8).

## Risks / Trade-offs

- A CLI update changes how it names an MCP tool or streams chat completions: the new test
  fails loudly with the tools it was offered printed; that is the smoke's job.
- Two more requests in each tool turn: seconds per test; each new or changed test stays
  under 60 s by `--durations`, or the build report says which waits and the human decides.

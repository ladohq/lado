## 1. The fakes

- [x] 1.1 `tests/fake_endpoint.py`: `WROTE`, `LADO_WRITE`, `SEND_CALL`, `_lado_step`; `Anthropic`
  and `Responses` run shell → `list_agents` → `send_message` → end, a LADO step only when
  offered (D2); `tool_result(call)` on both (D3). Check: new tests in
  `tests/test_fake_endpoint.py` (the write after the read, no tool not offered, an error result
  kept), seen red first; the existing ones green.
- [x] 1.2 `tests/fake_endpoint.py`: `ChatCompletions` (D1) with the same script and
  `tool_result`. Check: new tests in `tests/test_fake_endpoint.py`: the probe takes it for chat
  completions, the shell → read → write sequence, text for a request with no tools or no LADO
  tool, 401 and 400; seen red first.

## 2. The smoke

- [x] 2.1 `tests/smoke/test_smoke.py`: `check_lado_tools` (D4); used in `turn_with_tools`,
  `test_auto_mode_of_the_human_leaves_a_claude_agent_on_a_server_lado_s_tools` and
  `test_codex_runs_on_a_server_with_its_tools_and_no_login`; new
  `test_a_cli_on_a_server_calls_lado_s_tools[kilo|opencode]` (D5). Check: each passes locally
  (`uv run pytest -m smoke -n0 -v --durations=0 -k "<cli> and <test>"`), at most 60 s.
- [x] 2.2 Each provider's tool test red on a path broken on purpose, then green (D7): an error
  answer of `list_agents`, a `send_message` that writes nothing, and once for Claude Code the
  fake's offered-guard taken out with the tool absent. Nothing under `src/` committed. Check:
  each break, its command and its red line in `build-report`.

## 3. The cell and the docs

- [x] 3.1 `scripts/smoke_ci.py run`: `--durations=0` (D6); its docstring. Check:
  `tests/test_smoke_ci.py`'s expected command lines changed first and seen red, then green.
- [x] 3.2 `docs/testing.md`: the cell's command; the smoke section says what each CLI's smoke
  proves of the hooks and of LADO's tools, and the three scripted fakes with one script.
  Check: read against the code; `make lint`, `make test`.

## 4. CI and the review

- [x] 4.1 The pull request with its check instructions; CI green, the eight smoke cells with no
  skip; each new or changed test's own time from `--durations` on Linux and macOS in
  `build-report`, at most 60 s or the human asked.
- [x] 4.2 The run's artifact `smoke-review` updated with the red/green results and attached to
  LAD-322.

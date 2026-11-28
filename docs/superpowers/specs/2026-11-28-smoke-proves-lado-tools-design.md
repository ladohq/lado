# The smoke proves each CLI's hooks and LADO's tools: design

Task: LAD-322. Change: `openspec/changes/smoke-proves-lado-tools/` (proposal, delta of
`continuous-integration`, `design.md` D1–D7).

## 1. Goal

Before the work on agents' access to LADO (a token per agent; `lado hook` and `lado mcp` in
a client half and a server half) changes them, the smoke must turn red, for each of Claude
Code, Codex, Kilo and OpenCode on Linux and macOS, when either path breaks:

- the CLI's hooks (or plugin) reaching LADO;
- the CLI calling a LADO tool through `lado mcp`, and that tool answering and changing
  LADO's state.

Nothing users see changes.

## 2. The review

67 smoke tests: 21 Claude Code, 18 Codex, 14 Kilo, 14 OpenCode. Collected with `-k <cli>`
for each CLI, every test falls in exactly one cell (21 + 18 + 14 + 14 = 67): none is left
out of CI by its name.

### 2.1 When the smoke runs

- Every push to `main`, the daily schedule on `main` (`47 3 * * *`), by hand, and on a pull
  request unless every file it changes is on `SMOKE_SKIP` (`web/`, `docs/`, `openspec/`,
  `tests/ui/`, `tests/js/`, the top-level Markdown documents, `.github/dependabot.yml`).
  `tests/test_ci_workflow.py` refuses a path of code on that list. `ci-ok` sees the smoke
  skipped only when `changes` said it is not needed.
- A cell passes only when pytest exits 0 and its summary has `passed` and no `skipped`; a
  missing CLI or tmux skips, so it is red. No gap found. Two small points: `xfailed` and
  `xpassed` pass the rule, but no smoke test is so marked (left as is, proposal); the log
  has no duration per test (fixed, D6).

### 2.2 Each test

| Test (cells) | What it proves | Can it pass with the path broken |
|---|---|---|
| `test_a_session_starts_takes_messages_and_stops` (all 4) | The session-start hook makes the supervisor idle; `lado mcp` answered `tools/list` (`mcp_ready`, recorded by `lado.mcp_stdio`); the prompt-submit hook confirmed the human's message; the turn's end with an error (`turn_error`); a worker's task delivered; `lado stop` leaves no process. Codex: its first input delivered instead of the message and the error (in code, not a skip). | No: `idle` comes only from a hook (an agent starts `starting`; `check_starts` only blocks), `delivered` only from `confirm_sent`/`confirm_channel` of a hook, `mcp_ready` only from `lado mcp`. |
| `test_the_session_s_model_reaches_the_cli` (all 4) | `lado start --model` reaches the CLI's request. | No. |
| `test_a_kits_mcp_server_sees_the_project_s_variable` (all 4) | A project's variable and secret reach a kit's MCP server. | No. |
| `test_each_clis_login_is_read_from_its_own_command` (all 4) | LADO's parser of each CLI's login status. | No. |
| Claude on a saved server: `..._no_login_and_no_first_run`, `test_nothing_of_the_human_s_claude_reaches_a_server`, `test_another_way_out_...` (3), `test_the_human_s_effort_...`, `test_a_turn_of_a_large_prompt_...` | A turn with a shell and a LADO tool runs on the server alone, with its key alone. | Yes, for the LADO tool: `turn_with_tools` waits for the result of `mcp__lado__list_agents`, which `Anthropic` asks for after the shell whether the CLI offered it or not; "No such tool" or an error of `lado mcp` comes back as a result too. Their point (keys, the server) holds. |
| `test_auto_mode_of_the_human_leaves_a_claude_agent_on_a_server_lado_s_tools` | Claude Code's only proof of "CLI → `lado mcp` → tool": the tool is asked only when offered. | Yes: the result's content is not read, so an error answer of `lado mcp` passes. |
| `test_codex_runs_on_a_server_with_its_tools_and_no_login` | Codex's only proof: `list_agents` is in the request's namespace and its result came back. | Yes, as above. |
| Kilo, OpenCode: a LADO tool | — | No such test: chat completions have no scripted turn; only `mcp_ready` shows `lado mcp` answered the list. |
| The rest of Claude (refusals ×5, compaction, `/model`, first run, `.mcp.json`) and Codex (`/model`, 503, 400, compaction, refusals ×2, shared login, modes ×3, subagents, sandbox git) | Each its own behaviour of the CLI at its version. | No, for what they claim; they do not claim the hook or tool path. |
| Kilo, OpenCode: the user's model memory, a server with its key (×2 modes), refusals (×4), a model's limit, the first message, a TUI plugin that does not load | Each its own behaviour. | No. |

### 2.3 What M1 needs and is missing

1. Hooks → LADO: covered for all four (session start or first input, delivery, turn end).
   Enough: the client-to-LADO transport is the same for every event; each event's handling
   is covered by the integration tests with the fake agent. A permission wait is not in the
   smoke for any CLI (out of scope, proposal).
2. `lado mcp` → a tool: Claude Code and Codex call one, but an error answer passes; Kilo and
   OpenCode call none.
3. Only a read: `list_agents` changes nothing, so a write the new seam loses passes.

## 3. The change

Fixes, each in `design.md`:

1. `ChatCompletions` fake with the scripted turn for Kilo and OpenCode (D1), checked by
   hand against both CLIs before this design (`design.md`, Context).
2. One script for the three fakes: shell → `list_agents` → `send_message` to the human →
   end; a LADO step only when offered (D2); each fake keeps each tool result's text and
   error flag (D3).
3. One check, `check_lado_tools`, in each CLI's tool test and in `turn_with_tools` (D4, D5);
   a new test for Kilo and OpenCode on a saved server.
4. `--durations=0` in the cell's command (D6).

Each check is shown red on a path broken on purpose, then green (D7).

Size: about 250–350 lines of diff without the documents, four fixes: one pull request.

## 4. Acceptance

- AC-1. Kilo and OpenCode: the new smoke test runs a turn on a saved `ChatCompletions`
  server in which the CLI runs the shell, calls `list_agents` and `send_message`, and passes
  `check_lado_tools`.
- AC-2. Claude Code and Codex: their tool tests and `turn_with_tools` pass
  `check_lado_tools`.
- AC-3. Each provider's tool test is red with `list_agents` broken to raise, red with
  `send_message` broken to write nothing, and green again after; the build report names the
  breaks and the red lines (`make test-smoke PROVIDER=<cli>` locally).
- AC-4. Claude's fake asks for a LADO tool only when offered; with the guard taken out on
  purpose the check still fails on an error answer (shown once for Claude Code).
- AC-5. A smoke cell's log holds pytest's durations table; every new or changed test is at
  most 60 s on its own line on Linux and on macOS, or the build report names what it waits
  for and the human is asked.
- AC-6. The smoke is green in CI in all eight cells with no skip; `make lint`, `make test`
  and `tests/test_ci_workflow.py` are green.
- AC-7. The review document (§2, updated with the build's red/green results) is attached to
  LAD-322.

## 5. Tests per requirement

| Requirement (delta) | Layer | Tests |
|---|---|---|
| The smoke proves each CLI's hooks and LADO's tools | smoke (real CLIs: only they run their MCP clients) | `test_a_cli_on_a_server_calls_lado_s_tools[kilo\|opencode]` (new); `test_auto_mode_..._lado_s_tools`, `test_codex_runs_on_a_server_with_its_tools_and_no_login`, the five tests over `turn_with_tools` (changed); `test_a_session_starts_takes_messages_and_stops` (unchanged, the hooks) |
| A smoke cell's log shows each test's own time | unit | `tests/test_smoke_ci.py`: the three expected command lines with `--durations=0` |

End to end: the smoke itself is the end-to-end layer here. Regression: `make lint`, `make
test`, the eight CI smoke cells (all smoke tests of each CLI, not only the changed ones).

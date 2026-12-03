## 1. The checks

- [x] 1.1 `tests/smoke/test_hook_waits.py`: the wrapper of D1 (start and end marks with
  times and its pid in a log in the test's folder, a sleep, then LADO's real hook) as a
  fixture that monkeypatches `base.hook_argv` for every event, sleeping on the event under
  test, and the short limit of D2 through `claude._timeout` and `codex.HOOK_TIMEOUTS`; the
  sleep a parameter, so each test can be shown red with it at 0. Check: the tests of 1.2
  to 1.5 use it.
- [x] 1.2 Claude Code: past the limit for `SessionStart`, `UserPromptSubmit`,
  `PermissionRequest`, `StopFailure`, `SessionEnd` (D4), parametrized `["claude"]`; each
  test under 60 s. Check: `make test-smoke PROVIDER=claude`, exit status read; red first
  with the sleep at 0 (AC-4).
- [x] 1.3 Claude Code `Elicitation`: the probe MCP server of D9 beside `probe_mcp.py` and
  its test. Check: as 1.2.
- [x] 1.4 Codex CLI: past the limit for `SessionStart`, `UserPromptSubmit`,
  `PermissionRequest`, `PostToolUse`, `Interrupt` (a refused approval or Esc), on the
  scripted `Responses` server. Check: `make test-smoke PROVIDER=codex`; red first.
- [x] 1.5 Kilo and OpenCode: the waits for `chat.message` and `event` (D5) and `dispose`
  at the CLI's own exit and at `tmux kill-server` (D6), parametrized `["kilo",
  "opencode"]`. Check: `make test-smoke PROVIDER=kilo` and `PROVIDER=opencode`; red first.
- [x] 1.6 Push and read CI's smoke cells on Linux and macOS for the four CLIs: every new
  test green, each under 60 s in `--durations` (a test over it moves to `tests/live/`,
  D7). A fact that differs by platform gets a per-platform assertion (D8). Done: all eight
  cells green, the longest new test 40.7 s; no fact differs by platform alone, a race
  (Codex's shell result) is printed, not asserted.

## 2. The facts in the documents

- [x] 2.1 `docs/design/agents.md`, "Hook events by CLI": the column "Past the limit" and
  "Source" of each row of AC-1 (test, CLI version, date, Linux/macOS), the async rows'
  reason, the Kilo and OpenCode paragraph and the row `dispose` (AC-2), the note on Kilo's
  MCP servers' last sentence, and the Notes bullet on the Agent API's protocol; a fact
  against the design as a finding there (AC-5). Check: read it; grep "not checked" in the
  section and justify each hit left.
- [x] 2.2 `docs/testing.md`: the smoke section names `test_hook_waits.py` and what it
  checks. Check: read it.
- [x] 2.3 `openspec/specs/agent-api`: only if the facts make the wording of "The protocol
  leans on no fact of a CLI nobody checked" wrong, a MODIFIED delta of its wording, every
  scenario kept, and `skip_specs` leaves `.openspec.yaml`; otherwise nothing. Check:
  `openspec validate cli-hook-wait-facts --strict`. Nothing: the wording holds; the two
  findings (agents.md, Notes) are for the design of the Agent API's client and server, not
  this requirement's.

## 3. Regression run

- [x] 3.1 `make lint`, `make test`, `openspec validate cli-hook-wait-facts --strict` and the
  trial archive (`--skip-specs` without a delta), each exit status read (AC-7).
- [x] 3.2 `make test-live-local` of the four CLIs on the branch (OpenRouter, about $0.13):
  quote each cell's result, time and cost in the build report and send the cost to the
  supervisor; above $1, stop and ask (AC-6, D10).
- [x] 3.3 The build report lists the tails: what was not checked and why, what was taken
  from a source instead of a test, and every finding against the design.

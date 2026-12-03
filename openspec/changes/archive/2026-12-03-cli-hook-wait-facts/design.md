## Context

The table "Hook events by CLI" in `docs/design/agents.md` lists, per CLI, each native hook
event LADO reports with its limit and what the CLI does past it. The requirement "The
protocol leans on no fact of a CLI nobody checked" of `openspec/specs/agent-api` names the
rows still marked "not checked" that must be checked before the server mode is the default.
The smoke (`tests/smoke/`) runs each real CLI in a real LADO session against a local
endpoint, on Linux and macOS in CI, at the pins of `scripts/smoke_ci.py`; the scripted
servers of `tests/fake_endpoint.py` (`Anthropic`, `Responses`, `ChatCompletions`) make a
CLI call its shell and LADO's tools without a model.

## Decisions

- D1. The checks run in the smoke's real LADO session (option A of the proposal): the test
  monkeypatches `base.hook_argv` (and so `hook_command`) so that every hook LADO writes is
  `python -I tests/smoke/slow_hook.py <log> <event> <seconds>` around LADO's real hook: the
  wrapper appends `start <event> <time> <pid>` to a log in the test's folder, sleeps (0 s
  for every event but the one under test), appends `end <event> <time> <pid>`, and then
  execs LADO's hook with its stdin. Reason: the facts must hold for the config LADO writes;
  the wrapper is the one piece both families share (the plugin takes its argv from
  `hook_argv` too); wrapping every event gives the times of the CLI's next hook, and the
  pid lets the test time the hook's kill. (Planned as `sh -c` on the event under test
  alone; changed while building for those two reasons.)
- D2. Claude Code and Codex get a short limit only for the event under test, through the
  existing seams: `claude._timeout` and `codex.HOOK_TIMEOUTS`. Limit 3 s, sleep 15 s.
  Reason: well apart, so "killed at the limit", "waited for the hook" and "went on without
  it" read clearly from the log's times and the endpoint's request times. Two events keep
  LADO's own limit instead, so the fact holds for LADO's config: Codex's `Interrupt` (3 s,
  its cap; planned as 1 s) and Claude Code's `SessionEnd`, which Claude Code bounds at 1.5 s
  when no `timeout` is set (found while building, read in its binary).
- D3. Past Claude Code's default of 600 s is not waited for. The test sets an explicit
  `timeout`; the row cites the place in the binary (2.1.295 or the pin then) where a hook
  without `timeout` takes the default on the same path, or says it was not found. Reason:
  a smoke test has 60 s.
- D4. What each check observes, per row: whether the wrapper's `end` line appears (the CLI
  let the hook finish or killed it); the time from the wrapper's `start` to the CLI's next
  step (the next model request at the endpoint, the next hook's `start`, the dialog or form
  in its window, or the process gone for `SessionEnd`); and whether the CLI says anything
  about the timeout in its window (captured as evidence, not asserted on its wording). The
  hook prints nothing past the limit, so "the output" is the fact that a killed hook's
  output is never read; this is written down, not re-tested, for rows LADO prints nothing
  in.
- D5. Kilo and OpenCode: the wrapper sleeps 15 s on `chat.message` (the plugin awaits
  `lado hook` there), and the test reads whether the turn's model request reached the
  endpoint before the wrapper's `end`. For `event`, it sleeps on `session.idle`, the test
  types the next message straight into the agent's window with tmux (LADO's own delivery
  would wait for the idle), and reads whether that turn's model request comes before the
  `end`; it also records whether other events of that time reached the plugin while the
  handler slept (the plugin handles them one by one or not).
- D6. `dispose`: the wrapper on `dispose` only marks its start and end (no sleep). Two ends
  per CLI: its own exit command typed into its window, and `tmux kill-server` of the test's
  tmux server, as `lado stop` ends it. The fact is whether `start` (and `end`) of
  `dispose` appear within a few seconds of each end, and whether LADO records the agent's
  end. At its own exit the test asks for LADO's record; at `kill-server` only for the start,
  as on CI's Linux runner Kilo's hook died with the CLI before it reached LADO.
- D7. One test file, `tests/smoke/test_hook_waits.py`; tests parametrized by
  `smoke_provider` per CLI they concern (a parameter, not a skip: CI's smoke cell counts a
  skip as a failure and picks tests by `-k <provider>`, so a test of Kilo and OpenCode
  names neither CLI, or the other's variant would be picked and skip). One test per CLI and
  fact group, each under 60 s; a test that cannot fit moves to `tests/live/` (the step's
  threshold).
- D8. The tests assert the behaviour seen, per platform when Linux and macOS differ
  (`sys.platform`), so a new pin that changes it turns the smoke red and the table is
  revisited; a race (Codex's shell result during `PostToolUse`) is printed, not asserted.
  Red first: each assertion is shown failing with the wrapper's sleep set to 0, quoted in
  the build report. For Kilo's and OpenCode's two waits a sleep of 0 cannot fail them (a
  CLI that waits for a handler that ends at once looks like one that does not), so they are
  shown red with counterfeits instead: a handler that returns at once while its end mark
  comes later, and a next prompt typed after the handler's end would be.
- D9. A Claude Code `Elicitation` needs an MCP server that asks for one: a small probe
  server beside `probe_mcp.py` (`form_mcp.py`), in the smoke repository's `.mcp.json`,
  which the supervisor loads (LADO's settings enable a repository's servers), and which
  answers a tool call with an elicitation request; the scripted `Anthropic` server calls
  that tool. (Planned as a kit's MCP server; the repository's file needs no worker.)
  `PermissionRequest` comes from a session in a mode that asks (not bypass) and the
  scripted shell call. `StopFailure` from a turn on the 401 endpoint.
- D10. The live run of AC-6 is `make test-live-local` of the four CLIs on the branch, as
  `live.yml`'s key reaches only main and tags. Its cost is reported to the supervisor; above
  $1 the developer stops and asks.
- D11. Facts the tests cannot reach (if any, e.g. a dialog a CLI shows only on a real
  model) are taken from the CLI's source or bundle at its pin, with the place named; one
  that neither reaches gets its reason in the row, and the supervisor is told.

## Risks

- A fact may break the protocol's design (e.g. a CLI that does not wait for the plugin's
  `chat.message` handler, so a turn may start before its event reaches the server). It is
  written in Notes and reported, not fixed (AC-5).
- The smoke cells grow by the longest new test; a test past 60 s moves to `tests/live/`.
- The tests reach into `base.hook_argv`, `claude._timeout` and `codex.HOOK_TIMEOUTS`: a
  rename breaks them loudly, which is wanted.

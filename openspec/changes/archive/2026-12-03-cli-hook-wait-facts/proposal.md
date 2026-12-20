Task: LAD-350

## Why

The Agent API's protocol (openspec/specs/agent-api, "The protocol leans on no fact of a CLI
nobody checked") is built so that it needs none of the facts the table "Hook events by CLI"
of `docs/design/agents.md` still marks "not checked": its client ends before any hook's
limit, and an agent's end is known from its window, not from a `session_end` hook. The
requirement asks that these facts be checked against the real CLIs before the server mode
becomes the default. The client's retries and its on-disk queue lean on them, so they are
checked first, before any of the Agent API is built into the server.

Why they are still unchecked: LADO's own hooks never run past a limit (the longest is
Claude Code's session start, at most 20 s of a 600 s limit, and a read-only agent's git
snapshot of 2 s), so no session ever showed what a CLI does past one; Claude Code's and
Codex's `Stop` were checked by hand, once, because the turn-end delivery depends on them.
For Kilo and OpenCode no bundle was read for whether the CLI awaits the plugin's handlers,
and the smoke cannot tell a CLI that waits from one that does not while the hook is quick.
`dispose` was never seen to run: the smoke ends a session with `lado stop`, which checks
the processes, not that hook.

The open facts:

- what Claude Code does with the turn and the hook's output past a hook's limit, for
  `SessionStart`, `UserPromptSubmit`, `StopFailure`, `SessionEnd`, `PermissionRequest`,
  `Elicitation`; and for Codex CLI `SessionStart`, `UserPromptSubmit`, `Interrupt`,
  `PermissionRequest`, `PostToolUse`. Claude Code's async hooks (`PostToolUse`,
  `PostToolUseFailure`, `ElicitationResult`) have no limit: the CLI does not wait for
  them, and the row says so as its reason;
- whether Kilo and OpenCode wait for the plugin's `chat.message` and `event` handlers;
- whether Kilo and OpenCode run the plugin's `dispose` at their exit.

Each fact is checked on Linux and on macOS, the two systems of CI's smoke cells.

Options weighed for how a check makes a hook outlast its limit:

- A (taken): the smoke's real LADO session, with the test making LADO's hook command a
  wrapper that marks its start, sleeps past the limit, marks its end and then runs LADO's
  hook, and giving the CLI a short limit for it. The CLI runs with the config, the trust,
  the async flags and the plugin LADO really writes, so a fact holds for LADO's agents;
  the cost is that the tests reach into LADO's config writers (`base.hook_argv`,
  `claude._timeout`, `codex.HOOK_TIMEOUTS`) by monkeypatch, so a rename there breaks them
  loudly.
- B: each CLI run alone with a probe config of its own (hooks or a plugin written by the
  test). Independent of LADO's code, but it repeats per CLI what LADO already settles
  (Codex's hook trust hashes, Claude Code's first run, OpenCode's plugin package), and a
  fact measured on a config LADO does not write may not hold for LADO's.
- C: read each CLI's source or bundle only. No test to rerun on the next version, and the
  task asks for a test wherever one can be written.

## What Changes

- A new smoke test file, `tests/smoke/test_hook_waits.py`, with one test per fact group and
  CLI, each under 60 s, asserting what the CLI was seen to do, so the next pin that changes
  it turns the smoke red. The tests are written red first against a wrapper that does not
  sleep.
- `docs/design/agents.md`, "Hook events by CLI": the column "Past the limit" of each row
  above holds the fact, for Linux and macOS (one line when they agree, each named when they
  differ), and the column "Source" the test, the CLI's version, the date and the platform;
  the paragraph on Kilo and OpenCode says whether each waits for `chat.message` and
  `event`; the row `dispose` and the note on Kilo's MCP servers say whether `dispose`
  runs, by the way the CLI ended. A fact that breaks the protocol's design is written as a
  finding in the table's Notes: what changes and where in the design.
- `docs/testing.md`: the smoke section names the new file and what it checks.
- The spec `agent-api`: at most the wording of the requirement "The protocol leans on no
  fact of a CLI nobody checked" and its scenario "The checks before the default"; no rule
  changes, so the change has no delta unless the wording needs one.
- No version bump of its own and no CHANGELOG.md line: tests and docs only, users see
  nothing.

## Scope

- `tests/smoke/test_hook_waits.py` and whatever small probe it needs beside it under
  `tests/smoke/` (an MCP server that asks for an elicitation), `tests/smoke/conftest.py`
  only for a shared fixture.
- `docs/design/agents.md` ("Hook events by CLI" and its Notes), `docs/testing.md`.
- The wording of the requirement above in `openspec/specs/agent-api/spec.md`, through a
  delta, only if the facts make its wording wrong.

## Out of scope

- Any change of the product (`src/lado/`): the Agent API in the server, its client, the
  hooks' events and the queue are later tasks of the same epic; a fact that breaks their
  design is recorded, not fixed here.
- Measuring the spec's numbers (the client's deadlines, the queue's caps): a task of its
  own at the epic's end.
- Claude Code's and Codex's `Stop`: already checked by hand and outside the requirement.
- Past Claude Code's default limit of 600 s itself: a smoke test cannot wait 10 minutes;
  the test sets an explicit short `timeout`, and the row cites the place in the binary
  where the default and an explicit `timeout` meet (see design D3).
- Codex's `SessionEnd`: LADO does not use it (`providers/codex.py:58`), so it has no row.
- The epic's files under `docs/epics/`: they belong to the epic.

## Acceptance criteria

- AC-1: In `docs/design/agents.md`, "Hook events by CLI", no row the requirement names has
  "not checked" in "Past the limit" without a reason: Claude Code's `SessionStart`,
  `UserPromptSubmit`, `StopFailure`, `SessionEnd`, `PermissionRequest`, `Elicitation` and
  Codex's `SessionStart`, `UserPromptSubmit`, `Interrupt`, `PermissionRequest`,
  `PostToolUse` say what the CLI does with the turn and with the hook's output past the
  limit; Claude Code's three async rows give their reason (the CLI does not wait).
- AC-2: The paragraph on Kilo CLI and OpenCode says, for each CLI, whether it waits for the
  plugin's `chat.message` handler and for its `event` handler before it goes on, and the row
  `dispose` says whether each runs it when the CLI exits by its own command and when its
  tmux server is killed (as `lado stop` does).
- AC-3: Every fact names its source: a test (its name, the CLI's version, the date, Linux
  or macOS), or, where no test can show it, the place in the CLI's source or bundle with its
  version; a fact that differs between Linux and macOS names each.
- AC-4: The new smoke tests pass in CI's smoke cells on Linux and macOS for all four CLIs
  at their pins, each test under 60 s by `--durations`; each was seen red first against a
  wrapper that does not sleep (or a handler that does not), quoted in the build report.
- AC-5: A fact that contradicts the protocol's design (e.g. a CLI that does not wait for
  the plugin) is a finding in the table's Notes and in the build report, and the supervisor
  is told; nothing in `src/lado/` changes.
- AC-6: The live tests of the four CLIs pass on the pull request's branch
  (`make test-live-local`, OpenRouter), and their cost is reported to the supervisor.
- AC-7: `make lint`, `make test` and `openspec validate cli-hook-wait-facts --strict` pass,
  and the pull request's `ci-ok` is green.

## Impact

- `tests/smoke/`, `docs/design/agents.md`, `docs/testing.md`; at most the wording of one
  requirement of `agent-api`.
- Users: nothing changes. Version: no bump of its own (tests and docs).
- CI: each smoke cell runs a few more tests (on three workers, the cell's time grows by
  about its longest new test).

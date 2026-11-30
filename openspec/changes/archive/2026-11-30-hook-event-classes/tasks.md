## 1. Red first

- [x] 1.1 Unit tests in `tests/test_providers.py`, written before the code: for each provider
  of `providers.names()`, every native of `provider.events` gets one of `NEEDS_ANSWER`,
  `NOTIFICATION` from `event_class`; every neutral event that some provider's `events`
  maps onto, and `CONVERSATION_START` and `CONVERSATION_END` (only a payload gives them),
  has a default class in `base.EVENT_CLASSES`; each provider's `event_classes` names only
  natives of its own `events` (AC-1, AC-3). Seen red by leaving one neutral event out of
  `EVENT_CLASSES` (e.g. `HOOK_ERROR`), recorded in the build report with the failing line.
- [x] 1.2 Unit test: `event_class` gives the classes of AC-2 for Claude Code, Codex, Kilo and
  OpenCode, the refinements among them (`StopFailure`, `Interrupt`, `tui.ready`,
  `tui.silent`); an unknown native (`event_class(claude, "NoSuchEvent")`) raises
  `ValueError` (AC-2, AC-3). Check: `uv run pytest -n0 tests/test_providers.py -k class`.

## 2. The classes

- [x] 2.1 `providers/base.py`, after the neutral events: `NEEDS_ANSWER = "needs_answer"`,
  `NOTIFICATION = "notification"`, with a comment giving the rule (the CLI waits for the
  hook and acts on what LADO's handling gives back: its printed output, or the hook's end
  where LADO holds the CLI until it is ready; else a notification; the same for every CLI;
  unsettled: needs an answer); `EVENT_CLASSES`: `SESSION_START` and `CONVERSATION_START`
  needs an answer (a start the CLI may hold: Claude Code's first turn waits for LADO's MCP
  tools), `TURN_END` needs an answer (its output hands over the queue or "go on"),
  `PROMPT_SUBMIT` needs an answer (the CLI waits for its hook while LADO takes a read-only
  agent's git snapshot, `hooks._turn_start`; review finding F1), `WAITING`, `RESUMED`,
  `SESSION_END`, `CONVERSATION_END`, `HOOK_ERROR` notifications (LADO prints nothing for them). On `Provider`: `events: Mapping[str, str]`
  (native → neutral) and `event_classes: Mapping[str, str] = {}` (native → class, the
  refinements). `event_class(provider, native)`: `ValueError` for a native not in
  `provider.events`, else the refinement, else `EVENT_CLASSES[neutral]`. Export the two
  classes and `event_class` from `providers/__init__.py`. Check: 1.1 and 1.2 green.
- [x] 2.2 The providers: `events = EVENTS` on `ClaudeProvider`, `CodexProvider` and
  `OpenCodeFamily`; refinements, each with a one-line reason: Claude Code `StopFailure`
  notification (its output is ignored, `output_ignored`); Codex `Interrupt` notification
  (the same); Kilo and OpenCode `tui.ready` and `tui.silent` notification (the TUI plugin
  and the server plugin's timer drop the hook's stdout and nothing waits for it). No other
  code reads the class. Check: `make test`, unchanged count plus the new tests.

## 3. Documents

- [x] 3.1 docs/design/agents.md, by the status-from-hooks paragraph: the two classes, the
  rule, the refinements and that nothing acts on the class yet; docs/design/modules.md, the
  `providers/` line: `base.py` holds the event classes and `event_class`. No step numbers or
  epic links. Check: read against the code.
- [x] 3.2 `openspec validate hook-event-classes --strict` and the trial archive in a copy
  (`.lado/sdlc.md`, Checks) pass.

## 4. Checks

- [x] 4.1 `make lint`, `make test`, `uv run pytest -m integration -n auto` on no changed
  integration file (none changes; CI runs the layer); CI's `ci-ok` green. No CHANGELOG
  line, no manual check, no live run.

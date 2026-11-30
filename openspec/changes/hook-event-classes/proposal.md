Task: LAD-330

## Why

LADO knows what each hook event means for an agent's status (a turn's end, a wait, back to
work), but nowhere does it say whether the CLI waits for and uses LADO's answer to the
event. A turn's end does: its hook's output hands the agent its queue or tells it to go on
(`Provider.continue_output`), and Claude Code's session start holds the first turn until
LADO's MCP tools are listed (`Capabilities.hold_first_turn`); a turn's start holds a
read-only agent's turn while LADO takes its git snapshot. A tool's end is only news:
LADO records it, prints nothing, and the CLI goes on whatever the hook does.

Cause: the knowledge exists only as scattered code paths (`hooks.handle` returns output
for `TURN_END` alone; `Event.output_ignored` marks the turn ends whose output a CLI drops;
the TUI plugin of Kilo and OpenCode throws its hook's stdout away). A hook that one day
talks to a LADO server that may be down has to tell, from the event's name alone and before
any answer, whether the CLI is waiting for that answer. That needs the class as data.

Options weighed:

- A (taken): a class for each neutral event next to the neutral events in
  `providers/base.py`, a provider's refinements for its own native events where the
  default is wrong for its CLI, and one function `event_class(provider, native)`. Long-term
  cost: one table of nine entries and a few refinements; a new neutral or native event
  without a class fails a unit test.
- B: a class in every provider's `EVENTS` entry (`native: (neutral, class)`). Every reader
  of `EVENTS` changes, and the same class is written once per provider instead of once:
  four copies that can drift.
- C: a field of `Event`, set by `parse_event` from the payload. `parse_event` is the
  server's work once the hook is split in a client and a server half; the client must
  know the class before the server answers, from the native name alone.

## What Changes

- Each neutral hook event has a class, "needs an answer" (`NEEDS_ANSWER`) or "notification"
  (`NOTIFICATION`); `base.event_class(provider, native)` gives the class of a provider's
  native event: the provider's refinement when it has one, else its neutral event's class.
- The rule is one for every CLI: an event needs an answer when the CLI waits for the hook
  and acts on what LADO's handling gives back, its printed output or the moment the hook
  ends; every other event is a notification.
- Nothing acts on the class yet: the hook's behaviour, its output and argv, the agents'
  statuses stay as they are. Users see nothing; no CHANGELOG line; a patch.
- docs/design/agents.md (the hooks: the two classes) and docs/design/modules.md (the
  `providers/` line) say so.

## Scope

- `src/lado/providers/base.py` (the classes, `Provider.events`, `Provider.event_classes`,
  `event_class`), `src/lado/providers/__init__.py` (exports), `claude.py`, `codex.py`,
  `opencode_family.py` (`events = EVENTS` and their refinements); `tests/test_providers.py`;
  docs/design/agents.md, docs/design/modules.md; the new spec capability
  hook-event-classes.

## Out of scope

- Splitting `lado hook` into a client and a server half, and new hook arguments: a change of
  its own, which will be the first reader of the class.
- Any behaviour by class (an on-disk queue, retries, "the server was unreachable"): nothing
  needs it until the hook talks to a server.
- A per-CLI table of each event with every fact checked by hand on the CLI: a later change;
  the classes here rest on LADO's code and docs/design/agents.md.
- The turn ends Codex's journal gives (`CodexProvider.failed_turn`): they come from the
  session loop, not from a hook, so no hook waits for them.
- The hook's argv, output and the agent token check in `hooks.main`: unchanged.

## Acceptance criteria

- AC-1: Every native event of every provider (Claude Code, Codex, Kilo, OpenCode) has a
  class, one of the two; every neutral event has a default class, the two that only a
  payload gives (`CONVERSATION_START`, `CONVERSATION_END`) too. The unit test is seen red
  first with one neutral event left without a class.
- AC-2: `event_class` gives: Claude Code `Stop`, `SessionStart` and `UserPromptSubmit`
  need an answer, `StopFailure` and `PostToolUse` are notifications; Codex `Stop` and
  `UserPromptSubmit` need an answer, `Interrupt` is a notification; Kilo and OpenCode
  `session.idle` and `chat.message` need an answer, `tui.ready`, `tui.silent` and
  `permission.asked` are notifications. A turn's start (`PROMPT_SUBMIT`) needs an answer
  because the CLI waits for its hook while LADO takes a read-only agent's git snapshot
  (`hooks._turn_start`).
- AC-3: A refinement names only a native event of its own provider's `events`; a native
  event the provider does not have is refused (`ValueError`) rather than given a class.
- AC-4: Nothing calls `event_class` outside tests; the whole suite passes unchanged.
- AC-5: docs/design/agents.md and docs/design/modules.md say so; `openspec validate
  hook-event-classes --strict` and the trial archive pass; `make lint`, `make test` and
  `ci-ok` are green.

## Impact

- Users: nothing changes.
- Code: data and one function; no reader yet.
- Specs: a new capability hook-event-classes.

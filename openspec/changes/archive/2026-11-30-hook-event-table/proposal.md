Task: LAD-334

## Why

The hook-event-classes change gave every hook event a class from LADO's code alone. Nothing
records, per CLI, what the CLI does around LADO's hook: whether it waits for it, how long,
what it does with the hook's output, what it does when the hook runs past its limit or
prints nothing. These facts are spread over comments in `providers/`, paragraphs of
docs/design/agents.md and the CLIs' own sources. The coming protocol between the hook and
LADO's server needs them in one place, row by row, each with its source, and needs the
classes to agree with them.

Cause: each fact was checked when a feature needed it, and written where that feature lives.
Three loose ends of the classes' review stay open:

- Codex's `SessionStart` is "needs an answer", yet LADO prints nothing for it and does not
  hold Codex there: only Claude Code holds its first turn for LADO's MCP tools
  (`Capabilities.hold_first_turn`), and Codex's first turn waits for its `required` MCP
  server `lado` by itself (docs/design/agents.md, checked with 0.162). By the rule of the
  classes it is a notification.
- `EVENT_CLASSES[CONVERSATION_START]` (and `CONVERSATION_END`) is never reached through
  `event_class` for the four CLIs: only a payload gives these events (Claude Code's `/clear`
  and `/resume`), and the class goes by the native event. The test's fake provider maps
  them natively, so the entries are used and stay.
- A turn's start needs an answer for every agent, though only a read-only agent's hook does
  work the CLI waits for (the git snapshot): the class goes by the event, not by the role.

Options weighed:

- A (taken): one section of docs/design/agents.md, "Hook events by CLI", one table per CLI
  (Kilo CLI and OpenCode share one: the same plugin and events), each row with its source;
  a unit test that reads the tables and compares the native event, its neutral event and its
  class with the code. Long-term cost: a new or changed event fails the test until the table
  follows; the facts columns stay prose, checked by review.
- B: the table without a test. Cheaper now; it drifts from the code silently at the next
  provider change, the drift the protocol would then build on.
- C: generate the table from the code. The code holds only three of the eight columns; the
  rest are facts about the CLIs that no code states.

## What Changes

- docs/design/agents.md gets a section "Hook events by CLI": for Claude Code, Codex CLI, and
  Kilo CLI with OpenCode, a row per native event: the native event, the neutral event, the
  class (`event_class`), the hook's limit, what the CLI does with the hook's output, what it
  does past the limit, what an empty output means, and the source (a file and line of LADO's
  code, or a fact with the CLI's version and the date it was checked; "not checked" with the
  reason where neither exists). Notes under the tables cover the events only a payload
  gives, and that the class goes by the event, not by the role.
- Codex's `SessionStart` becomes a notification (`CodexProvider.event_classes`); nothing
  reads the class yet, so no agent behaves differently.
- A comment at `EVENT_CLASSES` says why the two payload-only events keep their entries.
- A unit test compares the tables with `provider.events` and `event_class`.
- Users see nothing; no CHANGELOG line; a patch.

## Scope

- docs/design/agents.md (the new section; the paragraph on the classes names Codex's
  `SessionStart` among the refinements and points at the section).
- `src/lado/providers/codex.py` (`event_classes`), `src/lado/providers/base.py` (the
  comment at `EVENT_CLASSES`).
- `tests/test_providers.py` (Codex's `SessionStart` class; the table test; the comment of
  `test_every_neutral_event_has_a_default_class`).
- A smoke run (`make test-smoke PROVIDER=...`, no model, free) for the facts it can reach.

## Out of scope

- Any change of the hooks' behaviour, argv or limits: the table describes them as they are.
- A queue of events and the protocol with the server: a change of their own, which will
  cite this section.
- Code that reads the class: nothing needs it until the hook talks to a server.
- Paid live runs: LADO's hooks end far within every limit (the start's MCP wait at most
  20 s against 600 s, the git snapshot at most 2 s), so the behaviour past the limit is
  never reached in practice; a fact neither code nor smoke can show is marked "not checked"
  with the reason (the human's decision).
- Removing `CONVERSATION_START` and `CONVERSATION_END` from `EVENT_CLASSES`: the fake agent
  of the integration tests reports them as native events and gets its class from them.

## Acceptance criteria

- AC-1: docs/design/agents.md has the section "Hook events by CLI" with a table for Claude
  Code, one for Codex CLI and one for Kilo CLI and OpenCode, one row per native event of
  `provider.events`, with the columns of What Changes.
- AC-2: Every row has a source: a file and line of LADO's code, or a fact with the CLI's
  version and the date checked (by hand, by a smoke run, or read in the CLI's source or
  binary), or "not checked" with the reason. No cell is guessed.
- AC-3: Notes under the tables say that `CONVERSATION_START` and `CONVERSATION_END` come
  only from a payload for these CLIs and take their native event's class, and why the
  defaults stay; and that a turn's start needs an answer for every agent though only a
  read-only agent's hook does work the CLI waits for.
- AC-4: `event_class(codex, "SessionStart")` is a notification; the unit test for it is
  seen red before the change of `codex.py`.
- AC-5: A unit test reads the tables of docs/design/agents.md and fails when a CLI's
  native events, their neutral events or their classes differ from the code; seen red with
  one class of the table changed.
- AC-6: `openspec validate hook-event-table --strict` and the trial archive pass;
  `make lint`, `make test` and `ci-ok` are green.

## Impact

- Users: nothing changes.
- Code: one class of Codex, a comment, two tests.
- Specs: hook-event-classes gets a scenario for a start the CLI does not wait at and a
  requirement that the documented table matches the code.

## Context

The hook-event-classes change gave each hook event a class from LADO's code. This change
writes down, per CLI, what the CLI does around LADO's hook, as the input of the protocol
between the hook and LADO's server, and closes three loose ends of that change's review.

## Decisions

### D1. One section of docs/design/agents.md, three tables

The section "Hook events by CLI" goes at the end of docs/design/agents.md under its own
`##` heading, with a `###` subsection per table: "Claude Code", "Codex CLI", "Kilo CLI and
OpenCode". Kilo and OpenCode share one table: the same plugin (`opencode_plugin.js`,
`opencode_tui_plugin.js`) and the same `EVENTS` (`opencode_family.py`); a fact that differs
between them says so in its cell. Each heading holds the `title` of its providers, which is
how the test finds a provider's table.

Columns, in this order: Native event | Neutral event | Class | Limit | Output | Past the
limit | Empty output | Source. The first three hold code values in backticks (`Stop`,
`turn_end`, `needs_answer`), the values `provider.events` and `event_class` give, so the
test compares them as text.

### D2. Sources

A row's Source names a file and line of LADO's code (`providers/claude.py:64`), or a fact
as "<CLI> <version>, <how>, <date>" where how is "by hand", "smoke", "read in its source"
or "read in its binary". A fact already in docs/design/agents.md or a provider's comment
keeps its version and how, with that place as the source. Facts neither the code nor the
docs hold are checked with a smoke run (`make test-smoke PROVIDER=<name>`, a local 401
endpoint, no model): the session start, the turn's start, a turn's end on an error (the
401), the exit, Kilo's and OpenCode's `tui.ready` and `dispose`. What a smoke run cannot
reach (past the limit for events other than `Stop`, a dialog's events) is "not checked:
LADO's hook ends far within the limit" or the reason that fits. No paid live run.

### D3. Codex's `SessionStart` is a notification (E1)

LADO prints nothing for it (`hooks.handle` returns output for `TURN_END` alone) and holds
nothing: `_wait_for_mcp` runs only with `hold_first_turn`, which Codex lacks, as its first
turn waits for its `required` MCP server. One entry in `CodexProvider.event_classes`, its
comment saying so; the test case `("codex", "SessionStart", NOTIFICATION)` red first.
Claude Code's `SessionStart` stays "needs an answer" (the MCP hold). Kilo's and OpenCode's
starts are notifications already.

### D4. The payload-only events keep their default classes (E2)

`event_class` goes by the native event, so for the four CLIs `CONVERSATION_START` and
`CONVERSATION_END` take the class of Claude Code's `SessionStart` and `SessionEnd`, and their
entries in `EVENT_CLASSES` are never read for them. The entries stay: the class must be
known before the payload is parsed, every neutral event has a default so a provider may map
a native event straight onto any of them, and the fake agent of the integration tests does
exactly that (`tests/integration/fake_provider.py`). A comment at `EVENT_CLASSES` and the
comment of `test_every_neutral_event_has_a_default_class` say so; the table's note too.

### D5. The class goes by the event, not by the role (E3)

A turn's start is "needs an answer" for every agent, as `event_class` takes no agent;
only a read-only agent's hook takes the git snapshot the CLI waits for. A note under the
tables says so. No code changes.

### D6. The table test

In `tests/test_providers.py`, parametrized over `providers.names()`: read
docs/design/agents.md, take the section "Hook events by CLI", the subsection whose heading
holds the provider's `title`, and the rows of its table (lines starting with `|`, past the
header and the separator); strip the backticks of the first three cells; assert that
`{native: (neutral, class)}` equals `{n: (provider.events[n], event_class(provider, n))}`,
the assertion message naming the provider. Payload-only neutral events are not rows: the
rows are native events. About 25 lines; seen red by changing one class in the table.

## Risks

- A smoke run needs the four CLIs installed; one not installed here is checked in CI's smoke
  cell or marked "not checked" with the reason, never guessed.

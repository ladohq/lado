# hook-event-classes Specification

## Purpose
The two classes of LADO's hook events, "needs an answer" and "notification": the rule
that gives each event its class, the same for every CLI, and how a provider refines it.

## Requirements

### Requirement: Every hook event has a class

Every neutral hook event SHALL have a class, "needs an answer" or "notification", and
every native event a provider maps onto a neutral one SHALL have a class through
`event_class(provider, native)`: the provider's refinement when it has one, else its
neutral event's class. A native event the provider does not map SHALL be refused, never
given a class.

#### Scenario: A native event gets its neutral event's class
- **WHEN** `event_class` is asked for Codex's `Stop`, which maps onto the turn's end
- **THEN** it gives "needs an answer", the turn end's class

#### Scenario: A provider refines its event
- **WHEN** `event_class` is asked for Claude Code's `StopFailure`, a turn's end whose hook
  output Claude Code ignores
- **THEN** it gives "notification"

#### Scenario: An event without a class
- **WHEN** a neutral event or a provider's native event has no class
- **THEN** the unit test that checks every event of every provider fails

#### Scenario: An event the provider does not have
- **WHEN** `event_class` is asked for a native event the provider does not map
- **THEN** it raises `ValueError` naming the provider and the event

### Requirement: The class follows what the CLI does with LADO's answer

An event SHALL be "needs an answer" when the CLI waits for its hook and acts on what LADO's
handling gives back: the hook's printed output, or the moment the hook ends where LADO holds
the CLI until it is ready. Every other event SHALL be "notification". The rule SHALL be the
same for every provider, kit and role; an event whose class the code does not settle SHALL
be "needs an answer".

#### Scenario: A turn's end
- **WHEN** an agent's turn ends and the CLI takes the hook's output as its next input
- **THEN** the event needs an answer

#### Scenario: A turn's start of a read-only agent
- **WHEN** an agent's turn starts and the CLI waits for the hook while LADO takes a
  read-only agent's git snapshot
- **THEN** the event needs an answer

#### Scenario: A tool's end
- **WHEN** a tool call of the agent ends and LADO only records that the agent works again
- **THEN** the event is a notification

#### Scenario: A readiness the CLI does not wait for
- **WHEN** the TUI of Kilo or OpenCode reports that it takes input and throws the hook's
  output away
- **THEN** the event is a notification

#### Scenario: A start LADO does not hold
- **WHEN** Codex CLI's session starts, LADO prints nothing for its hook and holds no first
  turn there, as Codex itself waits for its required MCP server
- **THEN** the event is a notification

### Requirement: The class changes nothing the hook does

The class SHALL be data only in the server half: no step of `hooks.handle` SHALL act on it,
and the hook's output and the agent's status SHALL be what they are without it. LADO SHALL
write each hook's class into its argv (`--class`), and the client SHALL use it only for its
budget of attempts in `server` mode (`openspec/specs/agent-api`); in `inprocess` mode the
client SHALL ignore it.

#### Scenario: The same hook
- **WHEN** any hook of any provider runs in `inprocess` mode
- **THEN** it reads, writes and prints what it did before classes existed

#### Scenario: The class in the argv
- **WHEN** a Claude Code agent is launched
- **THEN** its `Stop` hook's argv has `--class needs_answer` and its `PostToolUse` hook's
  `--class notification`, as `event_class` gives them

### Requirement: The documented hook events match the code

The project's design documents SHALL hold, for each agent CLI LADO supports, a table with
one row per native hook event: its neutral event, its class, the hook's limit, what the CLI
does with the output, past the limit and on an empty output, and the row's source. A unit
test SHALL fail when a table's native events, neutral events or classes differ from the code.

#### Scenario: A new native event
- **WHEN** a provider maps a native event that its table lacks
- **THEN** the unit test that compares the tables with the code fails

#### Scenario: A class changed on one side
- **WHEN** a row's class differs from what `event_class` gives for that native event
- **THEN** the unit test fails and names the CLI and the event

#### Scenario: A row's source
- **WHEN** a row is written
- **THEN** it names LADO's code, or a fact with the CLI's version and the date it was checked

#### Scenario: A fact nobody checked
- **WHEN** a cell's fact can be shown neither by LADO's code nor by a run of the CLI
- **THEN** the row says "not checked" with the reason instead of a guess

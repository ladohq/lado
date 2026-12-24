## MODIFIED Requirements

### Requirement: The class changes nothing the hook does

The class SHALL be data only in the server half: no step of `hooks.handle` SHALL act on it,
and the hook's output and the agent's status SHALL be what they are without it. LADO SHALL
write each hook's class into its argv (`--class`), and the client SHALL use it only for its
budget of attempts (`openspec/specs/agent-api`).

#### Scenario: The same hook
- **WHEN** any hook of any provider runs
- **THEN** it reads, writes and prints what it did before classes existed; its class changes only
  how long the client tries

#### Scenario: The class in the argv
- **WHEN** a Claude Code agent is launched
- **THEN** its `Stop` hook's argv has `--class needs_answer` and its `PostToolUse` hook's
  `--class notification`, as `event_class` gives them

## MODIFIED Requirements

### Requirement: A hook with a wrong token changes nothing

`lado hook` SHALL check the token of its environment against the session, agent and
launch of its arguments before it reads the agent's state, in both Agent API modes. A token
that is malformed, of another version, of a missing key, with a wrong signature or for
another session, agent or launch SHALL be refused: the hook SHALL change nothing, print
nothing and exit 0, and SHALL write one line to `hooks.log` and one to the error journal,
naming the session, the agent and why, never the token.

#### Scenario: Another launch's token
- **WHEN** a hook of w1's launch i runs with the token of w1's launch h
- **THEN** w1's status and messages are as before, the hook exits 0, and `hooks.log` and
  `errors.jsonl` each get one line saying the token was refused

#### Scenario: A forged token
- **WHEN** a hook runs with a token whose signature was changed
- **THEN** nothing changes and the refusal is logged, without the token's text

#### Scenario: The right token
- **WHEN** a hook of w1's launch i runs with w1's token of launch i
- **THEN** it works as before and logs nothing about the token

#### Scenario: Another agent's token through the server
- **WHEN** in `server` mode a hook whose arguments name w2 runs with w1's valid token of
  w1's current launch
- **THEN** neither w1's nor w2's status and messages change, the hook prints nothing and
  exits 0, and `hooks.log` and `errors.jsonl` each get one line saying the token was
  refused

### Requirement: lado mcp with a wrong token serves nothing

`lado mcp` SHALL check the token against its environment's `LADO_SESSION`, `LADO_AGENT` and
`LADO_INSTANCE` before it answers anything, in both Agent API modes; a wrong token SHALL end
it with a line on stderr, without serving a tool or writing `lado.db`, and SHALL be logged
as a hook's.

#### Scenario: A token for another agent
- **WHEN** `lado mcp` starts with `LADO_AGENT=w2` and w1's token
- **THEN** it exits without answering `initialize`, and the refusal is in `hooks.log` and
  `errors.jsonl`

#### Scenario: A token for another agent through the server
- **WHEN** in `server` mode `lado mcp` starts with `LADO_AGENT=w2` and w1's valid token of
  w1's current launch
- **THEN** it exits without answering `initialize`, records no readiness for w1 or w2, and
  the refusal is in `hooks.log` and `errors.jsonl`

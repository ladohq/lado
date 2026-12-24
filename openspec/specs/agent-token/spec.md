# agent-token Specification

## Purpose
The token every launch of an agent carries: what it proves, where it travels, the key that
signs it, and how `lado hook`, `lado mcp` and the login wait check it.

## Requirements

### Requirement: Every launch of an agent carries a token of its own

Every launch of an agent SHALL get `LADO_AGENT_TOKEN` among LADO's variables, a token that
names its session, its agent and its launch (`agents.instance`) under a signature of LADO's
key. The token SHALL be the same for every agent, role, kit and provider.

#### Scenario: A launch gets its token
- **WHEN** LADO launches agent w1 of session s with instance i
- **THEN** w1's environment has `LADO_AGENT_TOKEN`, and `agent_token.verify` of it gives
  `(s, w1, i)`

#### Scenario: A new launch, a new token
- **WHEN** w1 is launched again and gets instance j
- **THEN** its token gives `(s, w1, j)` and differs from the one of launch i

#### Scenario: Any provider
- **WHEN** an agent is launched on Claude Code, Codex, Kilo or OpenCode
- **THEN** its environment has its token, by the same rule

### Requirement: The token travels only in the agent's environment

The token SHALL reach the agent's CLI only through the launch file `env.json`, as LADO's
other variables do, and its hooks and `lado mcp` only through the CLI's environment. It
SHALL NOT be in a command line, in the tmux server's environment or in any file LADO writes
for the CLI's config.

#### Scenario: Not on the command line
- **WHEN** an agent is launched
- **THEN** neither its window's command nor its hook commands hold its token

#### Scenario: Not in a config file
- **WHEN** an agent is launched on any provider
- **THEN** no file under `LADO_HOME/agents/` holds its token once `env.json` is read

#### Scenario: Codex passes it by name
- **WHEN** a Codex agent's `lado mcp` entry is written
- **THEN** its `env_vars` names `LADO_AGENT_TOKEN` and its `env` holds no value of it

#### Scenario: Not in tmux's environment
- **WHEN** a supervisor's `lado mcp` starts a session's tmux server
- **THEN** that server's environment has no `LADO_AGENT_TOKEN`

### Requirement: LADO's key signs the tokens

The key SHALL be a file `LADO_HOME/agent-api/keys/<id>` of mode 600, in folders of mode 700
whatever the umask, made by the first token LADO makes. A check SHALL NOT make a key, and
SHALL refuse a token whose key id names no key file.

#### Scenario: The first token makes the key
- **WHEN** LADO makes its first token and `LADO_HOME/agent-api/` is not there
- **THEN** one key file is made, mode 600, its folders mode 700

#### Scenario: A key that is gone
- **WHEN** a hook checks a token whose key file was removed
- **THEN** the token is refused and no key is made

#### Scenario: The refusal of a gone key names the way out
- **WHEN** a running agent's token is refused because its key file is gone, e.g. after
  `LADO_HOME` was restored from a copy
- **THEN** the refusal's line in `hooks.log`, and what `lado mcp` and the login wait print,
  say to restart the session: `lado stop`, then `lado start`; the session's next launch
  gets a token of a new key

#### Scenario: A key that cannot be read
- **WHEN** a token's key file cannot be read (a folder in its place, a mode that refuses
  LADO's user, bytes that are not UTF-8, an empty file)
- **THEN** the token is refused as of a key that is gone, with the same way out, and no
  entry ends with a traceback; the session's next launch gets a token of a key it can read

#### Scenario: The key is no artifact
- **WHEN** an agent calls `write_artifact` with the path of the key file
- **THEN** the call is refused as a file of LADO's folder

### Requirement: A hook with a wrong token changes nothing

`lado hook` SHALL check the token of its environment against the session, agent and
launch of its arguments before it reads the agent's state. A token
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
- **WHEN** a hook whose arguments name w2 runs with w1's valid token of
  w1's current launch
- **THEN** neither w1's nor w2's status and messages change, the hook prints nothing and
  exits 0, and `hooks.log` and `errors.jsonl` each get one line saying the token was
  refused

### Requirement: lado mcp with a wrong token serves nothing

`lado mcp` SHALL check the token against its environment's `LADO_SESSION`, `LADO_AGENT` and
`LADO_INSTANCE` before it answers anything; a wrong token SHALL end
it with a line on stderr, without serving a tool or writing `lado.db`, and SHALL be logged
as a hook's.

#### Scenario: A token for another agent
- **WHEN** `lado mcp` starts with `LADO_AGENT=w2` and w1's token
- **THEN** it exits without answering `initialize`, and the refusal is in `hooks.log` and
  `errors.jsonl`

#### Scenario: A token for another agent through the server
- **WHEN** `lado mcp` starts with `LADO_AGENT=w2` and w1's valid token of
  w1's current launch
- **THEN** it exits without answering `initialize`, records no readiness for w1 or w2, and
  the refusal is in `hooks.log` and `errors.jsonl`

### Requirement: The login wait with a wrong token starts no CLI

The login wait SHALL check the token of the environment it holds against that
environment's `LADO_SESSION` and `LADO_AGENT` before it writes anything; a wrong token SHALL
end the window with a line, without starting the CLI or writing `lado.db`, and SHALL be
logged as a hook's.

#### Scenario: A forged token while waiting
- **WHEN** an agent's login wait holds a forged token
- **THEN** its CLI is not started, its state is as before, and the refusal is logged

### Requirement: An agent launched by an earlier LADO without a token

A login wait with no `LADO_AGENT_TOKEN` SHALL work as before, and `hooks.log` SHALL get one
line for it per launch of the agent; the error journal SHALL get none. A hook or `lado mcp`
with no token is of a launch older than the Agent API's address and SHALL end as agent-api's
"An agent launched without the server's address fails cleanly" and "A front without the
server's address answers with the restart notice" say.

#### Scenario: An update in place
- **WHEN** LADO is updated under a running session whose agents were launched without
  tokens, and their hooks and `lado mcp` run on
- **THEN** they change nothing in LADO's state, and `hooks.log` says each was launched by
  an older LADO and its session must be restarted

#### Scenario: The next launch has a token
- **WHEN** such an agent is launched again by the updated LADO
- **THEN** it carries a token, and its hooks are checked by it

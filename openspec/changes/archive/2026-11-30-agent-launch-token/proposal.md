Task: LAD-327

## Why

LADO's helper processes take an agent's word for who it is. `lado hook` acts for the
session, agent and launch its arguments name (`hooks.main`); `lado mcp` and the login wait
act for the `LADO_SESSION`, `LADO_AGENT` (and `LADO_INSTANCE`) of their environment
(`mcp_stdio.main`, `login_wait.main`). Any process of LADO's user that sets those values
speaks for any agent of any session. The coming Agent API, where these helpers become thin
clients of one LADO server, needs an identity the server can check instead of trust.

Cause: the identity was only ever used to route an agent's own calls, by processes LADO
starts itself, so nothing proved it. The launch's `instance` (new on every launch, kept in
`agents.instance`) fences off an earlier launch, but it is no secret.

Options weighed:

- A (taken): a token per launch, an HMAC-SHA256 of the session, the agent and the launch
  under a key of LADO's own in `LADO_HOME`, given to the agent among LADO's variables. The
  helpers check it and take the environment's or the arguments' identity only when the
  token confirms it. Long-term cost: one small module and a check at three entries; the
  Agent API's server later checks the same token, unchanged.
- B: a random secret per launch stored in `lado.db` and compared there. Needs a schema
  migration and a database read on every check (the lean `lado mcp` front reads none
  before it answers), and the server would have to share the database to check it.
- C: a signature by an asymmetric key. Nothing here needs a public side: the same LADO
  makes and checks the token, so it only adds a dependency or hand-written crypto.

Key rotation, which the plan named, needs LADO to remember which key signed each running
launch, which nothing records today; that would be a schema migration (a minor release, and
a way back that loses the database's changes since the upgrade) for a function nothing calls
yet. The human chose on 2026-11-29 to leave rotation out: the token carries its key's id, so
rotation can come later without changing the token.

## What Changes

- A new module `agent_token.py`: `mint(session, agent, instance) -> str` and
  `verify(token) -> (session, agent, instance)`; one signing key in
  `LADO_HOME/agent-api/keys/<id>` (mode 600, folders 700), made on first use by `mint`.
- Every agent launch gets `LADO_AGENT_TOKEN` among LADO's variables
  (`providers.base.agent_env`), so it travels only in the launch file `env.json`, as every
  variable does: never in a command line, the tmux server's environment or a CLI's config
  file. `lado mcp` gets it from the CLI's environment (Codex by its name in `env_vars`).
- `hooks.main`, `mcp_stdio.main` and `login_wait.main` check the token against the identity
  they act for. A wrong token: nothing is done (the hook exits 0, `lado mcp` serves no tool,
  the login wait starts no CLI); the refusal goes to `hooks.log` and the error journal,
  without the token. No token: an agent launched by an earlier LADO; it works as before and
  one line per launch goes to `hooks.log`.
- `tmux.without_agent_vars` drops `LADO_AGENT_TOKEN` with LADO's other identity variables.
- docs/design/agents.md (the agent's environment, hooks, `lado mcp`) and
  docs/design/modules.md (the new module) say so.
- A patch: no schema change, no new tool, option or command; nothing a user sees. No
  CHANGELOG line (the change is invisible).

## Scope

- `src/lado/agent_token.py` (new), `src/lado/providers/base.py` (`agent_env`,
  `mcp_server`), `src/lado/tmux.py`, `src/lado/hooks.py`, `src/lado/mcp_stdio.py`,
  `src/lado/login_wait.py`; unit tests (`tests/test_agent_token.py` new,
  `test_providers.py`, `test_tmux.py`, `test_runtime.py`, `test_mcp_stdio.py`,
  `test_login_wait.py`, `test_artifacts.py`); integration tests with the fake agent
  (`tests/integration/test_agents.py`); the live run's check that no hook ran without a
  token; docs/design/agents.md, docs/design/modules.md; a new spec capability `agent-token`.

## Out of scope

- Key rotation and the retirement of old keys: nothing records which key signed a running
  launch, and recording it needs a schema migration for a function nothing calls yet
  (the human's choice, 2026-11-29). The token's key id leaves room for it.
- Any transport (a socket, a server process): the helpers still open `lado.db` and the tmux
  server themselves; the token is checked in the same process.
- Permissions beyond today's: `COMMAND_TOOLS` and the read-only role stay where they are.
- The boundary of one user: every agent runs as LADO's user and can read another agent's
  token (its process environment, `LADO_HOME`). A separate user for the agents, a later
  stage, closes that; this change claims no more. The same holds for a kit's MCP servers and
  the agent's own commands, which see the agent's environment as they see `LADO_SESSION`
  today.
- Checking the instance in the login wait against the agent's current launch: the login
  wait does not check it today, and a token confirms the launch it was made for.
- A user-visible sign of the token (UI, `lado doctor`, the bug report): nothing to show.

## Acceptance criteria

- AC-1: `verify(mint(s, a, i))` gives `(s, a, i)`; a token changed in any part, of another
  version, or of a key id that has no key file is refused; `verify` never makes a key.
- AC-2: The key file is made on first `mint` with mode 600 in folders of mode 700, whatever
  the umask; two launches of the same `(s, a, i)` get the same token, two launches of the
  agent different ones.
- AC-3: Every provider's launch has `LADO_AGENT_TOKEN` in its environment (`env.json`) and
  nowhere else: not in its argv, not in any other file under `LADO_HOME/agents/`, not in the
  tmux server's environment; Codex's `lado mcp` entry names it in `env_vars`.
- AC-4: A hook with a token of another launch, agent or session, or a forged one, changes
  nothing in `lado.db`, exits 0 and writes one line to `hooks.log` and one to
  `errors.jsonl`, neither holding the token.
- AC-5: `lado mcp` with a wrong token serves no tool and logs as AC-4; the login wait with a
  wrong token writes nothing to `lado.db`, starts no CLI and logs as AC-4.
- AC-6: A hook, `lado mcp` and the login wait with no token work as before; `hooks.log` gets
  one line per launch for it, however many hooks run, and `errors.jsonl` none.
- AC-7: The key file cannot be attached with `write_artifact`.
- AC-8: The fake agent's hooks and `lado mcp` with the right token work, with a wrong one
  change nothing and log, with none work and log once (integration).
- AC-9: docs/design/agents.md and docs/design/modules.md say so; `openspec validate
  agent-launch-token --strict` and the trial archive pass; `make lint`, `make test`, the
  integration tests and `ci-ok` are green; `make test-live-local` passes for the four CLIs
  on the pull request's head, and no hook or `lado mcp` of the live run went without a
  token.
- AC-10: The manual check of the pull request passes on the human's macOS and on the Linux
  host: an update in place under a running session, then `lado stop` and `lado start`, then
  the way back to the previous release.

## Impact

- Users: nothing changes. Agents launched before the update keep working until their next
  launch; `hooks.log` names each once.
- Kits: nothing changes; the token is the same for every agent, role and kit.
- Specs: a new capability `agent-token`.

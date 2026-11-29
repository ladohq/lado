# A token per agent launch: design

Task: LAD-327. Change: `openspec/changes/agent-launch-token/` (its proposal, the delta of
the new capability `agent-token`, and `design.md` with decisions D1–D13). This document
puts them together for a reader new to the work.

## 1. The problem

`lado hook`, `lado mcp` and the login wait act for whichever agent they are told they
serve: the hook by its arguments, the other two by `LADO_SESSION`, `LADO_AGENT` and
`LADO_INSTANCE` in their environment. Any process of LADO's user that sets those values can
change any agent's status, read its messages or call LADO's tools in its name. The launch's
`instance` fences off an earlier launch, but it is printed in every hook command and is no
secret.

Root cause: the identity was made to route an agent's own calls between processes LADO
starts itself, and nothing ever needed to prove it. The Agent API that comes next turns
these helpers into clients of one LADO server, and that server needs an identity it can
check.

## 2. What is built

```
LADO launches agent A of session S, launch I
  └─ mint(S, A, I) ──> LADO_AGENT_TOKEN = v1.<key id>.<payload>.<mac>
       └─ env.json (600, read and removed by the window) ──> the CLI's environment
            ├─ the CLI's hooks:  lado hook … --session S --agent A --instance I
            │     refusal("hook", env, S, A, I)
            ├─ the CLI's lado mcp:  LADO_SESSION / LADO_AGENT / LADO_INSTANCE
            │     refusal("mcp", env, S, A, I)
            └─ (a CLI waiting for its login) the login wait
                  refusal("login-wait", held env, S, A)
```

`refusal` has three answers:

| Token | Answer | Logged |
|---|---|---|
| verifies to the identity the process acts for | go on | nothing |
| missing | go on, as before | `hooks.log`, once per launch |
| anything else (malformed, unknown key, bad signature, another launch) | stop: nothing done | `hooks.log` and the error journal, never the token |

An unknown key has an honest cause: the key file gone under running agents (`LADO_HOME/
agent-api` removed, `~/.lado` restored from a copy or moved). Its refusal names the way out,
restart the session (`lado stop`, then `lado start`), whose launches get a new key (D14).

The key is one file, `LADO_HOME/agent-api/keys/<16 hex>`, 32 random bytes as hex, mode 600
in folders of mode 700, made by the first `mint`. A check never makes a key.

## 3. Options weighed

- **A (taken): an HMAC token per launch** with a key of LADO's own. No database read, no
  schema change; the coming server checks the same token unchanged.
- **B: a random secret per launch in `lado.db`.** A migration, and a database read in the
  lean `lado mcp` front before its first answer; the server would have to share the
  database.
- **C: an asymmetric signature.** Nothing needs a public side; it only adds a dependency.

Rotation was weighed and left out by the human (2026-11-29): retiring a key "while a running
launch still uses it" needs a record of which key signed each launch, which is a schema
migration (a minor release, and a way back that loses the database's changes since the
update) for a function nothing calls. The token carries its key id, so rotation can come
later without a new token format.

Held against AGENTS.md's principles and the roadmap:

- **Neutral core:** one rule for every provider. It rests on what all four CLIs already
  do: pass their environment to their hooks (`LADO_HOME` reaches every hook today) and to
  `lado mcp` (Codex by the names of `env_vars`, which already lists all of the agent's
  variables). The live run checks it (D12).
- **One source of truth:** the identity stays where it is (`agents.instance`, the hook's
  argv, the environment); the token only confirms it. No second record of which key signed
  what.
- **No silent drops:** a CLI that drops the variable would look like an earlier LADO and
  pass; the live run's `hooks.log` check turns that into a red run.
- **Only what is used:** no rotation, no column, no UI.
- **Roadmap:** the helpers' split into client and server halves takes the token as the
  server half's input; the server later checks it over its socket.

## 4. Where the token never goes

- Command lines: hook commands carry session, agent and instance as today, no token.
- The tmux server's environment: `tmux.without_agent_vars` drops it, so a session a
  supervisor's `lado mcp` starts carries none of the supervisor's identity.
- The CLIs' config files: `mcp_server`'s `env` leaves it out; Claude Code's `mcp.json`,
  Codex's `config.toml` and the OpenCode family's config (and its `*_CONFIG_CONTENT`
  variable) hold no token.
- Logs and the journal: the reasons are fixed words; the token's text is in no message.
- Artifacts: the key is inside `LADO_HOME`, which `write_artifact` refuses.

The boundary of one user stays open: an agent can read another agent's environment or
`LADO_HOME`, as it can today. A separate user for the agents closes that later.

## 5. Tests

| Requirement | Layer | Tests |
|---|---|---|
| Every launch carries a token of its own | unit | `tests/test_agent_token.py` (round trip, deterministic, a new launch differs); `tests/test_providers.py` (every provider's launch env has it) |
| The token travels only in the agent's environment | unit | `tests/test_providers.py` (not in argv, not in any file under `LADO_HOME/agents/` but `env.json`, Codex `env_vars`); `tests/test_tmux.py` (`without_agent_vars`) |
| LADO's key signs the tokens | unit | `tests/test_agent_token.py` (mode 600/700 under umask 022, no key made by `verify`, a removed key, a path in the key id, two keys both verify); `tests/test_artifacts.py` (the key file is refused) |
| A hook with a wrong token changes nothing | unit + integration | `tests/test_runtime.py` beside the instance tests (`hooks.main`, each reason); `tests/integration/test_agents.py` (the fake agent's hook with a forged token) |
| `lado mcp` with a wrong token serves nothing | unit + integration | `tests/test_mcp_stdio.py` (`main` exits before `claim_stdio`); integration with the fake agent |
| The login wait with a wrong token starts no CLI | unit | `tests/test_login_wait.py` (no exec, no state write) |
| An agent launched by an earlier LADO works without a token | unit + integration | `tests/test_runtime.py`, `tests/test_mcp_stdio.py` (one line for many hooks); integration: the fake agent without a token works and logs once |
| Regression | all | `make test`, the integration tests, `make lint`; `make test-live-local` for the four CLIs with the `hooks.log` check |

Each refusal test is written first and seen red on main, where every token is accepted.

## 6. The manual check

The pull request carries the checklist from its first push (the brief's standing rule):
on the human's macOS with an agent of their choice, and on the Linux host by the supervisor
with Kilo or OpenCode, both natively, the branch's build as a wheel with its UI (`make dist`
in a separate clone, `uv tool install --force dist/lado-*.whl`).

1. **Update in place.** Start a session on the last release from PyPI, install the build
   over it without stopping it. The agents keep working (a message, a turn, a worker's
   report); `hooks.log` has one `no agent token` line per agent.
2. **Restart.** Restart `lado ui` (its server launches agents, and the old process mints no
   token), then `lado stop` and `lado start`. The agents work; `hooks.log` gets no new
   `no agent token` line; the key file is there with mode 600.
3. **Way back.** `uv tool install --force lado==<previous>`, restart the sessions: the agents
   work without tokens. No schema change, so no database restore.

The checklist tells the branch's build from the release by `direct_url.json` (their
`lado --version` is the same), works on Linux without Claude Code or Codex, uses trial files
instead of the real `~/.lado/lado.db`, never prints a key or token, and starts with
`env | grep -E 'LADO_|OPENROUTER|ANTHROPIC|CLAUDE_CODE'` and `unset` of leftovers.
`lado update` itself installs from PyPI only and stays an open check until the release
candidate.

## Context

Who an agent is reaches LADO's helpers in three ways today:

- `lado hook <event> --session S --agent A --instance I` (`providers.base.hook_argv`),
  written by each provider into its CLI's hook config; `hooks.main` ignores a launch other
  than the agent's current one (`current.instance != instance`: exit 0).
- `lado mcp` (`mcp_stdio.main`) reads `LADO_SESSION`, `LADO_AGENT` and `LADO_INSTANCE` from
  its environment. The server entry is `providers.base.mcp_server`:
  `{**agent_env(agent), "LADO_INSTANCE": agent.instance}`, and each provider writes that
  `env` into its CLI's config (Claude Code's `mcp.json`, Codex's `config.toml`, the
  OpenCode family's config, which also travels in `OPENCODE_CONFIG_CONTENT`/
  `KILO_CONFIG_CONTENT`).
- The login wait (`login_wait.main`) reads the environment LADO wrote for it and writes the
  agent's state (`window_opened`, `block`, `set_status`) before it execs the CLI.

Every hook process already depends on the CLI passing its environment on: `state.home()`
reads `LADO_HOME` from it, and the tests and live runs use a `LADO_HOME` other than the
default, so all four CLIs pass the agent's environment to their hooks. Claude Code and the
OpenCode family give a stdio MCP server their whole environment; Codex gives it a few of
its own variables, the literals of `env` and the names of `env_vars`, and LADO already
names every one of the agent's variables there (`codex._mcp_servers`, `environ` includes
`base.agent_env`'s names).

## Decisions

- D1. The token is `v1.<key id>.<payload>.<mac>`: the payload is the base64url (no padding)
  of the UTF-8 JSON array `[session, agent, instance]`, the mac the base64url of
  HMAC-SHA256 under the key over `v1|<key id>|<payload>`. The plan's string
  `v1|<session>|<agent>|<instance>` is ambiguous when a name holds `|`, which no rule of
  LADO forbids; signing the encoded payload binds the same three values without it. The
  token is deterministic: `mint` of the same launch gives the same token, so every caller of
  `agent_env` (the launch, `_layer_warnings`, Codex's `environ`) agrees with no cache.
- D2. `verify(token)` raises `agent_token.Refused(reason)` with a fixed reason (`malformed`,
  `unknown version`, `unknown key`, `bad signature`), never the token or its parts; the mac
  is compared with `hmac.compare_digest`. A key id must match `[0-9a-f]{16}` before any file
  is opened, so a token cannot name a path. `verify` opens the key read-only and never makes
  one. A key file that cannot be read (a folder, another mode, not UTF-8, empty) is
  `unknown key` too, as a removed one (D14), never a traceback.
- D3. One check for the three entries: `agent_token.refusal(where, env, session, agent,
  instance)` reads `LADO_AGENT_TOKEN` from `env` (the process's `os.environ`; the login
  wait's held environment) and returns `None` to go on, else why it stops (the reason, with
  its way out when it has one, D14), which `lado mcp` and the login wait print. A token that verifies to
  another `(session, agent, instance)` is `Refused("another launch")`; `instance=None` (the
  login wait) compares session and agent only. On a refusal it writes
  `<where> <session>/<agent>: agent token refused: <why>` to `hooks.log` and journals
  `telemetry.record(f"{where}:token", refused, provider=None, session, agent)`. A wrong token
  is not one of LADO's printed refusals that the error journal leaves out (error-journal
  spec): it means a forgery, a LADO bug or a key file lost under running agents (D14), an
  unexpected event. `where` is `hook`, `mcp` or
  `login-wait`.
- D4. No token: `refusal` returns `None` and writes `<where> <session>/<agent>: no agent
  token: launched by an earlier LADO, accepted until its next launch` to `hooks.log` once
  per launch. Once is kept by a marker `token-missing` in the agent's config folder
  (`providers.base.config_path`), made with `O_CREAT | O_EXCL`: the folder belongs to the
  launch (written anew at each launch, removed when the agent stops), so two hooks at once
  write one line and the next launch starts clean. When the marker cannot be made (no
  folder) the line is written anyway: it may repeat, it is never lost. Nothing goes to the
  error journal: an update in place is no error.
- D5. The key: `LADO_HOME/agent-api/keys/<id>`, 32 random bytes as hex text, the id 16 random
  hex. `mint` takes the key whose id sorts first among those it can read; with none it makes
  one: the folders with mode 700 (`mkdir` then `chmod`, whatever the umask), the key written to a temporary file of
  mode 600 in `keys/` and linked to its name (`os.link`), so no reader sees half a key. Two
  processes that make the first key at once may make two keys; both verify (D2 takes the
  token's id), and every later `mint` takes the first. Rotation is out of scope (proposal).
- D6. The token joins LADO's variables in `providers.base.agent_env` beside `LADO_SESSION`
  and `LADO_AGENT`, so it reaches the window only through `env.json` (`runtime._command`)
  and the login wait's file, and `agent_env.RESERVED_PREFIX` already keeps every layer from
  replacing it. `mcp_server` builds its `env` from `agent_env` without the token: the token
  is written into no CLI config file, and `lado mcp` inherits it from the CLI (Claude Code,
  Kilo, OpenCode: the whole environment; Codex: by its name in `env_vars`, see Context).
- D7. `tmux._INHERITED_AGENT_VARS` gets `LADO_AGENT_TOKEN`: a session or worker a
  supervisor's `lado mcp` starts must not run with the supervisor's token, and the tmux
  server's environment never holds one. A worker spawned under `LADO_AGENT_ENV=inherit`
  gets its own token from `agent_env`, which wins over the inherited layer.
- D8. `hooks.main` checks after the `lado.db`-exists early return and before
  `state.get_agent`, with the argv's session, agent and instance: a refused hook reads no
  state. The existing instance fence stays: a valid token of an earlier launch is already
  refused by D3, an old launch with no token is still fenced as today.
- D9. `mcp_stdio.main` checks after its `LADO_SESSION`/`LADO_AGENT` check and before
  `claim_stdio`, with `LADO_INSTANCE`; a refusal raises `SystemExit("lado mcp: the agent's
  token is refused: <why>")`, as its missing-variables refusal does. Claude Code and the
  OpenCode family then show LADO's server as failed; Codex, whose `lado` server is
  required, does not start. Both only on a forgery or a key that is gone (D14). The check
  imports the standard library and `lado.state` only until it logs (`lado.telemetry` then),
  so the lean front stays as fast (openspec `mcp-server-start`).
- D10. `login_wait.main` checks after it sets `LADO_HOME` from the held environment (so the
  key and `hooks.log` are the agent's LADO's) and before the first print; a refusal prints
  `LADO refused this window: its agent token is not valid (<why>)` and returns without the wait,
  the state writes or the exec. The token stays in the held environment the CLI is exec'd
  with.
- D11. Tests use the real key in the test's `LADO_HOME`; nothing is mocked in
  `agent_token`. The fake agent, told by its environment (`FAKE_AGENT_LAUNCH_TOKEN=<value>`
  replaces the token, `FAKE_AGENT_LAUNCH_TOKEN=` removes it; `FAKE_AGENT_TOKEN` is the fake
  login provider's login already), runs its hooks and its `lado mcp` so, which is
  how a forged and an old launch are made in the integration tests.
- D12. The live run proves the four CLIs pass the token: after the live tests the run's
  `hooks.log` must hold no `no agent token` and no `agent token refused` line. A CLI that
  drops the variable would otherwise pass silently as "an earlier LADO" (AGENTS.md, no
  silent drops). If one does, the build stops and the human chooses (the brief's rule).
- D13. A patch release: no schema change, no new tool, option or command. The way back is
  the previous release: it ignores `LADO_AGENT_TOKEN`; the key folder stays unused under
  `LADO_HOME` and goes with it on `lado uninstall`.
- D14. A wrong token has an honest cause too: the key file gone under running agents
  (`LADO_HOME/agent-api` removed, `~/.lado` restored from a copy or moved), or one that
  cannot be read (review E1, X1, X2: also not UTF-8 or empty). Every agent of every running
  session is then refused at once: their hooks do nothing and Codex does not start. The
  refusal stays (the human's comment at `design_ok`, 2026-11-29); its text names the way out: `unknown key: the key that signed it
  is gone from LADO_HOME/agent-api/keys or cannot be read; restart the session: lado stop,
  then lado start`. The relaunch mints with a key it can read, a new one when there is none
  (D5). Tests of their own cover it (`tests/test_agent_token.py`, `tests/test_mcp_stdio.py`,
  `tests/test_login_wait.py`, and a hook's in `tests/test_runtime.py`).

## Risks

- A CLI version that stops passing its environment to hooks or to `lado mcp` turns every
  check into "no token", which works but logs once per launch; the live run's check (D12)
  and the smoke catch it per release.
- The UI server (`lado server`) and the session loop launch agents in long-lived processes:
  after an update in place they mint nothing until restarted. The manual check says to
  restart `lado ui` after installing the branch's build.

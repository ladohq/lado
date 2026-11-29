# A token per agent launch: implementation plan

**Goal:** every launch of an agent carries `LADO_AGENT_TOKEN`, an HMAC token of its session,
agent and launch; `lado hook`, `lado mcp` and the login wait refuse a wrong token, and take
a missing one (an agent launched by an earlier LADO) as before, logged once per launch.

**Architecture:** a standard-library module `src/lado/agent_token.py` (mint, verify, one
check `confirm` for the three entries, the key file). `providers.base.agent_env` adds the
token, so it travels in `env.json` like LADO's other variables; `mcp_server` leaves it out
of the CLIs' config files; `tmux.without_agent_vars` drops it.

**Tech stack:** Python 3.10+ standard library (`hmac`, `hashlib`, `secrets`, `base64`,
`json`), pytest, the fake agent of `tests/integration/`.

**Spec:** `openspec/changes/agent-launch-token/` (proposal, the delta of `agent-token`,
`design.md` D1–D13) and `docs/superpowers/specs/2026-11-29-agent-launch-token-design.md`.

## Global constraints

- Token format (D1): `v1.<key id>.<payload>.<mac>`; payload = base64url without padding of
  `json.dumps([session, agent, instance], separators=(",", ":"))` in UTF-8; mac = base64url
  without padding of HMAC-SHA256(key, `v1|<key id>|<payload>`).
- Key id: 16 lowercase hex (`secrets.token_hex(8)`), checked by `[0-9a-f]{16}` before any
  file is opened. Key: `secrets.token_hex(32)` as the file's text.
- Key path: `LADO_HOME/agent-api/keys/<id>`, file 600, `agent-api/` and `keys/` 700 whatever
  the umask.
- Refusal reasons, exactly: `malformed`, `unknown version`, `unknown key`, `bad signature`,
  `another launch`.
- `hooks.log` lines, exactly: `<where> <session>/<agent>: agent token refused: <reason>` and
  `<where> <session>/<agent>: no agent token: launched by an earlier LADO, accepted until
  its next launch`; `<where>` is `hook`, `mcp` or `login-wait`.
- Journal: `telemetry.record(f"{where}:token", refused, None, session, agent)`; nothing for
  a missing token.
- Marker of the once-per-launch line: `token-missing` in `providers.base.config_path(agent)`,
  made with `os.O_CREAT | os.O_EXCL`.
- The token's text is never in a log line, an exception message, a test's output or an
  assertion message.
- No schema change, no CHANGELOG line, a patch. No epic numbering, step names or
  `docs/epics/` links in code, docs or specs.
- `agent_token` imports only the standard library, `lado.state` and `lado.telemetry`
  (both already loaded by `lado mcp`'s front and by every hook).
- Size: about 200 lines of code without tests and design documents; more: name what grows
  and ask the human.
- `make lint` reads Python blocks in Markdown, this plan's too.

## Review focus

1. A session or agent name with `|`, `.` or non-ASCII letters. Expected: the token round
   trips (Task 1's test with `"s|x.y"` and `"агент"`).
2. Two launches making the first key at once. Expected: both tokens verify; later mints use
   the first key by id (Task 1's test makes two keys by hand).
3. A hook whose agent's config folder is gone, with no token. Expected: it works and logs
   the line (may repeat), never raises (Task 3's test removes the folder).
4. A token with an extra `.` part, an empty part or bad base64. Expected: `malformed`,
   never a traceback (Task 1's parametrised test).
5. A supervisor's `lado mcp` that starts a worker under `LADO_AGENT_ENV=inherit`. Expected:
   the worker's own token, not the supervisor's (Task 2's test).

---

### Task 1: The token module (`agent_token.py`)

**Files:**
- Create: `src/lado/agent_token.py`
- Create: `tests/test_agent_token.py`

**Interfaces:**
- Produces: `agent_token.VARIABLE = "LADO_AGENT_TOKEN"`;
  `agent_token.mint(session: str, agent: str, instance: str) -> str`;
  `agent_token.verify(token: str) -> tuple[str, str, str]`, raising
  `agent_token.Refused(reason)` (an `Exception`, `str()` is the reason);
  `agent_token.confirm(where: str, env: Mapping[str, str], session: str, agent: str,
  instance: str | None) -> bool`;
  `agent_token.keys_dir() -> Path` (`state.home() / "agent-api" / "keys"`).

- [ ] **Step 1: Write the failing tests** in `tests/test_agent_token.py`, with the
  `lado_home` fixture:
  - `test_a_token_gives_back_its_launch` (also with `"s|x.y"`, `"агент"`);
  - `test_the_same_launch_gets_the_same_token_and_another_launch_another`;
  - `test_a_changed_token_is_refused`, parametrised over the payload, the mac, the key id,
    the version (`v2.`), an extra part, an empty part, bad base64: reasons as in the
    constraints;
  - `test_a_key_id_that_is_a_path_is_refused_before_any_file_is_opened` (`../../lado.db`);
  - `test_a_token_whose_key_is_gone_is_refused_and_no_key_is_made`;
  - `test_the_first_token_makes_a_key_of_mode_600_in_folders_of_700` under
    `os.umask(0o022)`;
  - `test_verify_makes_no_key` (empty `LADO_HOME`, `unknown key`, no `agent-api/`);
  - `test_two_keys_made_at_once_both_verify` (a second key file written by hand with an id
    that sorts after; a token of each verifies; `mint` uses the first);
  - `test_confirm_goes_on_with_the_right_token_and_logs_nothing`;
  - `test_confirm_stops_on_another_launch_and_logs_without_the_token` (reads `hooks.log`
    and `errors.jsonl`; asserts the token's text is in neither);
  - `test_confirm_without_a_token_logs_once_per_launch` (three calls, one line; no journal
    line; a new config folder after a relaunch logs again);
  - `test_confirm_without_a_token_and_without_a_folder_still_goes_on`;
  - `test_confirm_of_the_login_wait_checks_session_and_agent_only` (`instance=None`).

- [ ] **Step 2: Run them red.** `uv run pytest -n0 tests/test_agent_token.py`. Expected:
  collection error, no module `lado.agent_token`. Record it in the build report.

- [ ] **Step 3: Write the module.** The core, in this shape (D1, D2, D5):

```python
VARIABLE = "LADO_AGENT_TOKEN"
VERSION = "v1"
KEY_ID = re.compile(r"[0-9a-f]{16}")


class Refused(Exception):
    """A token that confirms nothing; its text is a fixed reason, never the token."""


def mint(session: str, agent: str, instance: str) -> str:
    key_id, key = _current_key()
    payload = _b64(json.dumps([session, agent, instance], separators=(",", ":")).encode())
    return f"{VERSION}.{key_id}.{payload}.{_mac(key, key_id, payload)}"


def verify(token: str) -> tuple[str, str, str]:
    parts = token.split(".")
    if len(parts) != 4 or not all(parts):
        raise Refused("malformed")
    version, key_id, payload, mac = parts
    if version != VERSION:
        raise Refused("unknown version")
    if not KEY_ID.fullmatch(key_id):
        raise Refused("malformed")
    key = _read_key(key_id)  # Refused("unknown key") when there is no such file
    if not hmac.compare_digest(mac, _mac(key, key_id, payload)):
        raise Refused("bad signature")
    try:
        claims = json.loads(_unb64(payload))
    except ValueError as exc:
        raise Refused("malformed") from exc
    if not (isinstance(claims, list) and len(claims) == 3):
        raise Refused("malformed")
    if not all(isinstance(claim, str) for claim in claims):
        raise Refused("malformed")
    return claims[0], claims[1], claims[2]
```

  `_current_key()` reads `keys_dir()` and takes the valid key whose id sorts first; with
  none it makes the folders (`mkdir(mode=0o700, parents=True, exist_ok=True)` then `chmod
  0o700` on both), writes the key to `keys/.<id>.<token_hex(4)>.tmp` opened with
  `os.O_WRONLY | os.O_CREAT | os.O_EXCL` and mode 0o600, `os.link`s it to `keys/<id>` and
  removes the temporary name. `_b64`/`_unb64` are base64url without `=` padding
  (`binascii.Error` is a `ValueError`). `confirm` (D3, D4) reads `env.get(VARIABLE)`; empty or
  missing: the once-per-launch line through the marker, `True`; else `verify` and compare
  with `(session, agent, instance)` (`instance is None`: the first two), a mismatch is
  `Refused("another launch")`; on `Refused` the refusal line and the journal, `False`. The
  log goes through `telemetry.bounded_append(state.home() / "hooks.log", line + "\n")`, as
  `hooks._log` does. The module's docstring states what the token proves, where it travels
  and that the boundary of one user stays open.

- [ ] **Step 4: Run them green.** `uv run pytest -n0 tests/test_agent_token.py`. Expected:
  all pass.

- [ ] **Step 5: Commit.** `git add src/lado/agent_token.py tests/test_agent_token.py`;
  message `Each agent launch can be given a token that proves which launch it is (LAD-327)`.

### Task 2: The token in the agent's environment, and only there

**Files:**
- Modify: `src/lado/providers/base.py` (`agent_env` near line 686, `mcp_server` near 856)
- Modify: `src/lado/tmux.py` (`_INHERITED_AGENT_VARS`, line 30)
- Test: `tests/test_providers.py`, `tests/test_tmux.py`, `tests/test_runtime.py`,
  `tests/test_artifacts.py`

**Interfaces:**
- Consumes: `agent_token.mint`, `agent_token.VARIABLE`, `agent_token.keys_dir`.
- Produces: `providers.base.agent_env(agent)["LADO_AGENT_TOKEN"]`; `mcp_server(agent).env`
  without it.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_providers.py`: `test_the_launch_token_is_in_the_environment_and_nowhere_else`,
    parametrised over the four providers, in the style of
    `test_a_key_is_in_the_environment_and_nowhere_else`: the launch's environment (the env
    `runtime._command` would write) has the token and `verify` gives the agent's launch; the
    argv and every hook command hold no token; no file under `lado_home / "agents"` holds
    the token's text, and for Kilo and OpenCode neither does `*_CONFIG_CONTENT`;
    `test_codex_names_the_token_for_lado_mcp`: `config.toml`'s `mcp_servers.lado.env_vars`
    has `LADO_AGENT_TOKEN`, `env` has no such key.
  - `tests/test_tmux.py`: `test_the_agent_token_is_no_variable_of_the_tmux_server`
    (`without_agent_vars({"LADO_AGENT_TOKEN": "x"}) == {}`).
  - `tests/test_runtime.py`: `test_a_worker_spawned_under_inherit_gets_its_own_token`
    (`LADO_AGENT_ENV=inherit`, the supervisor's token in `os.environ`; the worker's written
    `env.json` verifies to the worker's launch).
  - `tests/test_artifacts.py`: `test_the_agent_token_key_is_no_artifact` (after `mint`, the
    key file's path is refused with the "outside your folders" error).

- [ ] **Step 2: Run them red.** `uv run pytest -n0` on those node ids. Expected: the
  token is missing from the environment; the tmux and inherit tests fail; the artifact
  test passes already (the folder rule holds it): record it as a guard, not a red test.

- [ ] **Step 3: Implement.** In `agent_env`, after `LADO_AGENT`:
  `agent_token.VARIABLE: agent_token.mint(agent.session, agent.name, agent.instance)`, with
  a comment that it travels only in `env.json` (D6). In `mcp_server`: the `env` is
  `agent_env(agent)` without `agent_token.VARIABLE`, plus `LADO_INSTANCE`, with a comment
  that `lado mcp` inherits the token from the CLI (Codex by `env_vars`). In `tmux.py` add
  `"LADO_AGENT_TOKEN"` to `_INHERITED_AGENT_VARS`.

- [ ] **Step 4: Run them green**, then the files whole: `uv run pytest -n auto
  tests/test_providers.py tests/test_tmux.py tests/test_runtime.py tests/test_artifacts.py`.

- [ ] **Step 5: Commit.** Message `Every agent launch carries its token in its environment
  only (LAD-327)`.

### Task 3: The three entries check it

**Files:**
- Modify: `src/lado/hooks.py` (`main`, line 332)
- Modify: `src/lado/mcp_stdio.py` (`main`, line 421)
- Modify: `src/lado/login_wait.py` (`main`, line 69)
- Test: `tests/test_runtime.py` (beside `test_hooks_of_a_finished_worker_are_ignored`),
  `tests/test_mcp_stdio.py`, `tests/test_login_wait.py`, `tests/test_error_journal.py`

**Interfaces:**
- Consumes: `agent_token.confirm`, `agent_token.mint`, `agent_token.VARIABLE`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_runtime.py`: `test_a_hook_with_another_launch_s_token_changes_nothing`
    (the supervisor's `UserPromptSubmit` with the token of an earlier instance: status not
    busy, `hooks.main` returns 0, one refusal line in `hooks.log`, one journal line at
    `hook:token`, the token's text in neither); `test_a_hook_with_a_forged_token_changes_nothing`;
    `test_a_hook_with_its_own_token_works`; `test_hooks_without_a_token_work_and_log_once`
    (three hooks, one line); `test_a_hook_without_a_token_and_a_config_folder_works`.
  - `tests/test_mcp_stdio.py`: `test_lado_mcp_with_a_wrong_token_ends_before_it_serves`
    (`main()` raises `SystemExit` with "token is refused"; `claim_stdio` not called, through
    a monkeypatched `claim_stdio` that fails the test); `test_lado_mcp_without_a_token_serves_and_logs_once`.
  - `tests/test_login_wait.py`: `test_the_login_wait_with_a_wrong_token_starts_no_cli`
    (`os.execvpe` and `state.window_opened` monkeypatched to fail the test; the line
    `LADO refused this window: its agent token is not valid` printed; the file removed as
    before); `test_the_login_wait_with_its_token_starts_the_cli`.

- [ ] **Step 2: Run them red.** Expected on the unchanged entries: the wrong-token tests
  fail (the hook marks the agent busy, `lado mcp` claims stdio, the login wait execs), the
  no-token tests fail on the missing `hooks.log` line.

- [ ] **Step 3: Implement** (D8, D9, D10).
  - `hooks.main`: after the `lado.db` check, `if not agent_token.confirm("hook",
    os.environ, session, agent, instance): return 0`.
  - `mcp_stdio.main`: after the variables check, `if not agent_token.confirm("mcp",
    os.environ, session, agent, os.environ.get("LADO_INSTANCE", "")): raise
    SystemExit("lado mcp: the agent's token is refused (hooks.log)")`.
  - `login_wait.main`: after `LADO_HOME`/`LADO_TMUX_SOCKET` are set from the held env,
    `if not agent_token.confirm("login-wait", env, session, agent, None):` print the line
    and `return`.
  - Each entry's docstring names the check in one sentence.

- [ ] **Step 4: Run them green**, then `uv run pytest -n auto tests/test_runtime.py
  tests/test_mcp_stdio.py tests/test_login_wait.py tests/test_error_journal.py
  tests/test_read_only_hooks.py tests/test_lazy_imports.py`.

- [ ] **Step 5: Commit.** Message `Hooks, lado mcp and the login wait refuse a wrong agent
  token (LAD-327)`.

### Task 4: End to end with the fake agent

**Files:**
- Modify: `tests/integration/fake_agent.py` (its docstring and its environment)
- Test: `tests/integration/test_agents.py`

- [ ] **Step 1: The fake agent's switch** (D11): with `FAKE_AGENT_LAUNCH_TOKEN` in its environment
  it sets `LADO_AGENT_TOKEN` to that value (empty: removes it) before it runs any hook or
  starts `lado mcp`; the docstring says so.
- [ ] **Step 2: Write the failing tests** in `tests/integration/test_agents.py`:
  `test_an_agent_with_a_forged_token_changes_nothing` (a worker started with a forged
  token: its hooks leave it `starting`, its `lado mcp` lists no tools, `hooks.log` has the
  refusal lines and `errors.jsonl` the `hook:token` and `mcp:token` lines, none with the
  token); `test_an_agent_with_its_token_works` (a turn and a reply, no token line in
  `hooks.log`); `test_an_agent_launched_without_a_token_works_and_is_logged_once` (many
  hooks and `lado mcp`, one line).
- [ ] **Step 3: Run them red on main**, in a separate worktree so the branch is not
  touched: `git worktree add "$TMPDIR/red" origin/main`, copy the changed
  `tests/integration/fake_agent.py` and `tests/integration/test_agents.py` into it, and run
  `uv run pytest -m integration -n0 tests/integration/test_agents.py -k token` there: the
  forged-token test fails (every token is accepted); then `git worktree remove
  "$TMPDIR/red"`. Then green on the branch: the same command.
- [ ] **Step 4: Commit.** Message `The fake agent proves the token's check across processes
  (LAD-327)`.

### Task 5: The live run proves every CLI passes the token

**Files:**
- Modify: `tests/live/conftest.py` (the session fixture's end)

- [ ] **Step 1:** At the end of each live test's session, assert that `LADO_HOME/hooks.log`
  has no `no agent token` and no `agent token refused` line (D12), with a message that names
  the line's `<where> <session>/<agent>` part only.
- [ ] **Step 2:** `uv run pytest -m live --collect-only -q` collects; say "written, not run"
  in the build report until the live run.
- [ ] **Step 3: Commit.** Message `The live run fails when a CLI drops the agent token
  (LAD-327)`.

### Task 6: Documents

**Files:**
- Modify: `docs/design/agents.md` (the agent's environment: `LADO_AGENT_TOKEN` among LADO's
  variables, in `env.json` only, `lado mcp` by inheritance and Codex's `env_vars`; hooks and
  `lado mcp`: the check and its three answers; the login wait)
- Modify: `docs/design/modules.md` (a line for `agent_token.py`)
- Modify: `AGENTS.md` (the Layout line of `src/lado/` gets `agent_token.py`; it stays at
  most 200 lines)

- [ ] **Step 1:** Write them true to the code; no epic numbering.
- [ ] **Step 2:** `make lint`, `uv run pytest -n0 tests/test_agents_md.py`.
- [ ] **Step 3: Commit.** Message `The design documents describe the agent token (LAD-327)`.

### Task 7: The regression run, the pull request and its checks

- [ ] **Step 1:** `make lint`; `make test`; `uv run pytest -m integration -n auto
  tests/integration/test_agents.py tests/integration/test_mcp_start.py
  tests/integration/test_read_only.py tests/integration/test_provider_logins.py`;
  `openspec validate agent-launch-token --strict`; the trial archive of the settings.
- [ ] **Step 2:** Open the pull request from `feature/lad-327-agent-launch-token` to `main`
  with the manual checklist of the design doc, section 6, from its first push.
- [ ] **Step 3:** `make test-live-local` for the four CLIs on the pull request's head (about
  $0.12); a CLI whose hooks or `lado mcp` lack the token stops the build and goes to the
  human with options.
- [ ] **Step 4:** `ci-ok` green.

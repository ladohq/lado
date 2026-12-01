# Live runs on demand: implementation plan

**Goal:** `make test-live-local [PROVIDER=…]` runs the live tests of one CLI or all four:
Claude Code on the human's subscription, Codex, Kilo and OpenCode on OpenRouter. It reports
each CLI's result, time and cost. The key and the token reach only the tests, and a real
CLI's test decides by a rule which credentials its CLI sees.

**Architecture:** a standard-library script `scripts/live_run.py` that reuses
`scripts/smoke_ci.py`'s redaction and pass rule. A subscription mode in `tests/live_models.py`.
Two helpers in `tests/real_clis.py` (`clear_credentials`, `files_holding`), used by the
smoke and live fixtures.

**Tech stack:** Python 3.10+ standard library, pytest, GNU make.

**Spec:** `openspec/changes/live-run-on-demand/` (proposal, delta of
`continuous-integration`, `design.md` D1–D15) and
`docs/superpowers/specs/2026-11-28-live-run-on-demand-design.md`.

## Global constraints

- Nothing under `src/` changes. A product defect found on the way goes to the human first.
- `scripts/live_run.py` imports only the standard library and its sibling `smoke_ci`.
- Neither secret is ever printed, logged, written unredacted outside the run's 700 work
  folder, or put in `OPENROUTER_API_KEY` of a child process.
- Token file: `~/.config/lado-live/claude-oauth-token`, mode 600 (`st_mode & 0o077 == 0`).
- Claude Code's subscription model: `claude-haiku-5-5`. The OpenRouter models come from
  `.github/workflows/live.yml`'s matrix.
- OpenRouter: `https://openrouter.ai/api/v1`; usage at `GET /key`, field `data.usage`.
- No epic numbering, step names or `docs/epics/` links in code, docs or specs.
- `AGENTS.md` stays at 200 lines: edit the `make test-live` line, add none.
- `make lint` reads Python blocks in Markdown, this plan's too: format them.
- Budget: OpenRouter spending for the work is capped at $10, and debugging runs count. If
  the three OpenRouter CLIs' measured cost × 8 is more than what is left, or debugging spent
  more than $2, stop and tell the supervisor with the numbers.
- Time: the run of all four takes at most 30 minutes. A new or changed smoke test takes at
  most 60 s by `--durations`.

## Review focus

1. A token file with a trailing newline or CRLF from a paste. Expected: stripped; the token
   works.
2. The run started from inside a Claude Code agent's shell (LADO's container): the outer
   agent's `CLAUDE_CODE_*` variables must not reach the test's Claude. Expected: removed by
   `clear_credentials` (Task 1's test names `CLAUDE_CODE_SESSION_ID`).
3. `PROVIDER=claude` with no `OPENROUTER_API_KEY`. Expected: Claude runs; nothing asks for the
   key (Task 3's test).
4. OpenRouter's usage lagging behind the last request. Expected: re-read until two reads
   agree (Task 3's test with a fake that changes once).
5. A provider's pytest killed by the time limit. Expected: red with "no summary", log
   redacted, the next provider still runs (Task 3's test with a fake pytest that exits 124 and
   prints no summary).

---

### Task 1: The credential rule and the secrets scan (`tests/real_clis.py`)

**Files:**
- Modify: `tests/real_clis.py` (replace `LOGIN_VARIABLES`)
- Modify: `tests/smoke/conftest.py:23,74-75`
- Create: `tests/test_real_clis.py`

**Interfaces:**
- Produces: `real_clis.clear_credentials(monkeypatch) -> None`,
  `real_clis.is_credential(name: str) -> bool`, `real_clis.TEST_HOMES`,
  `real_clis.files_holding(folders: Iterable[Path], secrets: Iterable[str]) -> list[Path]`.

- [ ] **Step 1: Write the failing tests**

```python
"""tests/real_clis.py's rules for what a real CLI sees: no model, no CLI."""

import os

import real_clis


def test_a_credential_is_known_by_its_name():
    for name in [
        "OPENROUTER_API_KEY",
        "GROQ_API_KEY",
        "GH_TOKEN",
        "ANTHROPIC_BASE_URL",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "CLAUDE_CODE_SESSION_ID",
        "CLAUDECODE",
        "OPENAI_BASE_URL",
        "CODEX_SANDBOX",
        "OPENCODE_CONFIG",
        "KILO_CONFIG",
        "LADO_LIVE_API_KEY",
        "AWS_SECRET_ACCESS_KEY",
        "PGPASSWORD",
    ]:
        assert real_clis.is_credential(name), name
    for name in [
        "PATH",
        "HOME",
        "LANG",
        "TERM",
        "SSL_CERT_FILE",
        "NODE_EXTRA_CA_CERTS",
        "HTTPS_PROXY",
        "XDG_STATE_HOME",
        "LADO_HOME",
        "CODEX_HOME",
        "CLAUDE_CONFIG_DIR",
    ]:
        assert not real_clis.is_credential(name), name


def test_clearing_leaves_the_test_s_own_homes(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-1")
    monkeypatch.setenv("CLAUDE_CODE_MESSAGING_TOKEN", "t")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    real_clis.clear_credentials(monkeypatch)
    assert "OPENROUTER_API_KEY" not in os.environ
    assert "CLAUDE_CODE_MESSAGING_TOKEN" not in os.environ
    assert os.environ["CODEX_HOME"] == str(tmp_path / "codex")
    assert os.environ["CLAUDE_CONFIG_DIR"] == str(tmp_path / "claude")
    assert os.environ["PATH"]


def test_files_holding_names_each_file_with_a_secret(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "settings.json").write_text('{"token": "sk-ant-oat01-xyz"}')
    (tmp_path / "a" / "clean.txt").write_text("nothing")
    (tmp_path / "b.log").write_bytes(b"\x00key sk-or-v1-abc\n")
    (tmp_path / "link").symlink_to(tmp_path / "b.log")
    found = real_clis.files_holding(
        [tmp_path, tmp_path / "missing"], ["sk-ant-oat01-xyz", "sk-or-v1-abc", ""]
    )
    assert sorted(found) == [tmp_path / "a" / "settings.json", tmp_path / "b.log"]
```

- [ ] **Step 2: Run it and see it fail**

Run: `uv run pytest tests/test_real_clis.py -n0 -v`
Expected: FAIL, `AttributeError: module 'real_clis' has no attribute 'is_credential'`.

- [ ] **Step 3: Implement**

In `tests/real_clis.py`, replace `LOGIN_VARIABLES` with:

```python
# What a variable's name says of it: a credential, or the namespace of an agent CLI or model
# provider. A real CLI's test removes all of them before its setup, then sets only what the
# setup names: a list of names to remove lags behind the providers each CLI reads.
CREDENTIAL_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "AUTH")
CLI_PREFIXES = ("ANTHROPIC_", "CLAUDE", "OPENAI_", "OPENROUTER_", "CODEX_", "OPENCODE", "KILO")
# The test's own folders for the CLIs (tests/conftest.py's claude_config and codex_home).
TEST_HOMES = ("CLAUDE_CONFIG_DIR", "CODEX_HOME")


def is_credential(name: str) -> bool:
    upper = name.upper()
    if upper in TEST_HOMES:
        return False
    return any(w in upper for w in CREDENTIAL_WORDS) or upper.startswith(CLI_PREFIXES)


def clear_credentials(monkeypatch) -> None:
    """Remove from the test's environment every variable a CLI could take for a login or a
    setting of its own; the test then sets what its CLI gets."""
    for name in [n for n in os.environ if is_credential(n)]:
        monkeypatch.delenv(name)


def files_holding(folders, secrets) -> list[Path]:
    """Every file (no link) under `folders` whose bytes hold one of `secrets`."""
    wanted = [s.encode() for s in secrets if s]
    found = []
    for folder in folders:
        if not Path(folder).is_dir():
            continue
        for path in Path(folder).rglob("*"):
            if path.is_file() and not path.is_symlink():
                data = path.read_bytes()
                if any(s in data for s in wanted):
                    found.append(path)
    return found
```

In `tests/smoke/conftest.py`, import `clear_credentials` instead of `LOGIN_VARIABLES`. Replace
`for key in LOGIN_VARIABLES: monkeypatch.delenv(key, raising=False)` with
`clear_credentials(monkeypatch)`, placed **before** `monkeypatch.setenv("HOME", …)`, so the
fixture's own settings come after it.

- [ ] **Step 4: Run the unit tests**

Run: `uv run pytest tests/test_real_clis.py -n0 -v`
Expected: 3 passed.

- [ ] **Step 5: Leftover (a), red then green, in LADO's container**

Before Step 3, on `origin/main`'s code, with the container's `OPENROUTER_API_KEY` in the
environment:

`uv run pytest -m smoke -n0 -v -k "test_each_clis_login_is_read_from_its_own_command and (kilo or opencode)" > "$TMPDIR/smoke-a.log" 2>&1; echo $?`

Expected before: exit 1, both cases failed (Kilo and OpenCode found the key). Expected after
Step 3: exit 0, 2 passed, with no `env -u`. Then run the whole smoke for all four providers
(`make test-smoke > "$TMPDIR/smoke.log" 2>&1`). It must be green with `--durations` under
60 s per test. Put both exit codes and the summary lines in the build report.

- [ ] **Step 6: Commit**

```bash
git add tests/real_clis.py tests/test_real_clis.py tests/smoke/conftest.py
git commit -m "A real CLI's test clears credentials by a rule, not a list (LAD-323)"
```

### Task 2: Claude Code on a subscription token in the live tests

**Files:**
- Modify: `tests/live_models.py` (`CLAUDE_TOKEN`, `subscription`, `endpoint_problem`, `_claude`,
  and each setup returning its credential)
- Modify: `tests/live/conftest.py` (`live_provider`, the secrets check,
  `pytest_runtest_makereport`)
- Modify: `tests/live/test_live.py:339-393` (`check_models`: the dated id; the key check moves
  to the conftest)
- Modify: `tests/test_live_models.py`

**Interfaces:**
- Consumes: `real_clis.clear_credentials`, `real_clis.files_holding` (Task 1).
- Produces: `live_models.CLAUDE_TOKEN = "LADO_LIVE_CLAUDE_OAUTH_TOKEN"`,
  `live_models.subscription() -> bool`, `live_models.same_model(used: str, model: str) -> bool`,
  `live_models.secrets() -> tuple[str, ...]`. Each `SETUPS[p](model, folder)` returns every
  variable its CLI needs, its credential included.

- [ ] **Step 1: Write the failing tests** in `tests/test_live_models.py`

```python
TOKEN = "sk-ant-oat01-the-human-s-token"


@pytest.fixture
def subscription_env(monkeypatch):
    for name in [*live_models.MODEL_VARIABLES.values(), live_models.ENDPOINT_MODEL]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv(live_models.ENDPOINT, raising=False)
    monkeypatch.setenv(live_models.CLAUDE_TOKEN, TOKEN)
    monkeypatch.setenv(live_models.MODEL_VARIABLES["claude"], "claude-haiku-5-5")


def test_claude_on_a_subscription_token_gets_it_and_no_endpoint(subscription_env, tmp_path):
    assert live_models.endpoint_problem("claude") is None
    variables = live_models.SETUPS["claude"]("claude-haiku-5-5", tmp_path)
    assert variables["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN
    assert variables["ANTHROPIC_MODEL"] == "claude-haiku-5-5"
    assert "ANTHROPIC_BASE_URL" not in variables
    assert "ANTHROPIC_AUTH_TOKEN" not in variables
    assert written(tmp_path) == {}


def test_a_subscription_token_without_a_model_names_the_model(subscription_env, monkeypatch):
    monkeypatch.delenv(live_models.MODEL_VARIABLES["claude"])
    assert live_models.MODEL_VARIABLES["claude"] in live_models.endpoint_problem("claude")


def test_an_endpoint_and_a_token_together_are_refused(subscription_env, monkeypatch):
    monkeypatch.setenv(live_models.ENDPOINT, ENDPOINT)
    problem = live_models.endpoint_problem("claude")
    assert live_models.ENDPOINT in problem and live_models.CLAUDE_TOKEN in problem


def test_the_machine_s_own_token_is_not_a_subscription_run(monkeypatch):
    monkeypatch.delenv(live_models.ENDPOINT, raising=False)
    monkeypatch.delenv(live_models.CLAUDE_TOKEN, raising=False)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", TOKEN)
    assert live_models.ENDPOINT in live_models.endpoint_problem("claude")


@pytest.mark.parametrize("provider", ["codex", "kilo", "opencode"])
def test_an_endpoint_setup_hands_its_cli_the_key_variable(endpoint_env, provider, tmp_path):
    variables = live_models.SETUPS[provider](live_models.endpoint_model(provider), tmp_path)
    assert variables[live_models.API_KEY] == SECRET


def test_a_dated_model_id_is_the_test_s_model():
    assert live_models.same_model("claude-haiku-5-5", "claude-haiku-5-5")
    assert live_models.same_model("claude-haiku-5-5-20261015", "claude-haiku-5-5")
    assert not live_models.same_model("claude-sonnet-5-5", "claude-haiku-5-5")
    assert not live_models.same_model("claude-haiku-5-5-preview", "claude-haiku-5-5")
```

Also check the existing tests of the module. One that compares a setup's whole result (the
Claude endpoint setup) now also sees `LADO_LIVE_API_KEY` for the three others. Adjust them
to the new return values.

- [ ] **Step 2: Run them and see them fail**

Run: `uv run pytest tests/test_live_models.py -n0 -v`
Expected: the new tests FAIL (`AttributeError: … 'CLAUDE_TOKEN'`).

- [ ] **Step 3: Implement `tests/live_models.py`**

```python
# Claude Code's subscription instead of the endpoint: a long-lived token (`claude setup-token`)
# the tests give the CLI as CLAUDE_CODE_OAUTH_TOKEN. Only this variable of the tests turns it
# on, never a login or a CLAUDE_CODE_OAUTH_TOKEN found on the machine.
CLAUDE_TOKEN = "LADO_LIVE_CLAUDE_OAUTH_TOKEN"


def subscription() -> bool:
    return bool(os.environ.get(CLAUDE_TOKEN))


def secrets() -> tuple[str, ...]:
    """The values no file a test leaves may hold: the endpoint's key and the token."""
    return tuple(v for v in (os.environ.get(API_KEY), os.environ.get(CLAUDE_TOKEN)) if v)


def same_model(used: str, model: str) -> bool:
    """`used`, as an answer names its model, is `model` or its dated id (`<model>-20261015`)."""
    return used == model or re.fullmatch(re.escape(model) + r"-\d{8}", used) is not None
```

In `endpoint_problem(provider)`, first:

```python
if provider == "claude" and subscription():
    if endpoint():
        return f"set one of {ENDPOINT} and {CLAUDE_TOKEN}, not both"
    if not os.environ.get(MODEL_VARIABLES["claude"]):
        return f"{CLAUDE_TOKEN} is set without a model: set {MODEL_VARIABLES['claude']}"
    return None
```

In `_claude`, first:

```python
if subscription():
    return {
        "CLAUDE_CODE_OAUTH_TOKEN": os.environ[CLAUDE_TOKEN],
        "ANTHROPIC_MODEL": model,
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": model,
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
```

`_codex` returns `{API_KEY: os.environ[API_KEY]}`, and the OpenCode-family setup adds
`API_KEY: os.environ[API_KEY]` to its dict. Add `import re`. Update the module docstring:
Claude Code reaches the endpoint, or Anthropic's API on a subscription token.

- [ ] **Step 4: Use it in `tests/live/conftest.py`**

`live_provider`, in place of the loop over `real_clis.LOGIN_VARIABLES`:

```python
folder = codex_home if name == "codex" else tmp_path
folder.mkdir(parents=True, exist_ok=True)
variables = live_models.SETUPS[name](MODELS[name], folder)  # reads the values first
real_clis.clear_credentials(monkeypatch)
for variable, value in variables.items():
    monkeypatch.setenv(variable, value)
```

Then add a fixture that checks after each live test:

```python
@pytest.fixture(autouse=True)
def no_secret_left(isolated, lado_home):
    """After each live test, before its home is removed: neither the endpoint's key nor the
    subscription token is in a file of LADO's home, the test's Claude config, Codex home or
    state; env.json, an agent's environment for its window, is removed once read."""
    secrets = live_models.secrets()
    yield
    folders = [lado_home]
    folders += [os.environ.get(v) for v in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_STATE_HOME")]
    holding = [
        p for p in real_clis.files_holding(filter(None, folders), secrets) if p.name != "env.json"
    ]
    assert not holding, f"a secret is in: {sorted(map(str, holding))}"
```

The fixture depends on `isolated`, so it is torn down before `isolated`. Pass the secrets to
`real_clis.keep_evidence(item, …, live_models.secrets())` in `pytest_runtest_makereport`. If
the fixture finds a file of LADO's own state (`lado.db`, `hooks.log`, an agent's
`settings.json` that LADO wrote), that is a product defect. Do not work around it: stop and
tell the supervisor.

Update the conftest's docstring: the endpoint, or Claude Code's subscription token.

- [ ] **Step 5: `tests/live/test_live.py`, `check_models`**

Replace `assert used - {"<synthetic>"} <= {model}, (agent.name, used)` with:

```python
assert all(live_models.same_model(u, model) for u in used - {"<synthetic>"}), (agent.name, used)
```

Delete the `if key := os.environ.get(API_KEY):` block (the conftest's check replaces it). Drop
`API_KEY` from the import if it is now unused. Update the docstring.

- [ ] **Step 6: Run the unit tests and collect the live ones**

Run: `uv run pytest tests/test_live_models.py tests/test_real_clis.py -n0 -v`, then
`uv run pytest -m live --collect-only -q > "$TMPDIR/collect.log" 2>&1; echo $?`.
Expected: all pass, and the live tests collect with no error.

- [ ] **Step 7: Commit**

```bash
git add tests/live_models.py tests/live/conftest.py tests/live/test_live.py tests/test_live_models.py
git commit -m "Live tests run Claude Code on a subscription token of their own (LAD-323)"
```

### Task 3: The command, `scripts/live_run.py`

**Files:**
- Create: `scripts/live_run.py`
- Create: `tests/test_live_run.py`
- Modify: `Makefile` (target `test-live-local` after `test-live`, and in `.PHONY`)

**Interfaces:**
- Consumes: `smoke_ci.redact(folder, secret)`, `smoke_ci.summary(log)`,
  `smoke_ci.passed(line, code)`, `smoke_ci.PINS`, `smoke_ci.LIVE_LIMIT`.
- Produces (for the tests):
  - `PROVIDERS = ("claude", "codex", "kilo", "opencode")`, `CLAUDE_MODEL = "claude-haiku-5-5"`,
    `OPENROUTER = "https://openrouter.ai/api/v1"`,
    `TOKEN_FILE = Path.home() / ".config" / "lado-live" / "claude-oauth-token"`.
  - `matrix_models(text: str) -> dict[str, str]`, live.yml's provider → model.
  - `read_token(path: Path) -> tuple[str, str]`, (token, "") or ("", reason).
  - `key_usage(base: str, key: str) -> tuple[float | None, float | None, str]`,
    (usage, limit_remaining, error).
  - `settled_usage(base, key, wait: float = 10, tries: int = 6)`, the same triple.
  - `pytest_command(provider: str) -> list[str]`.
  - `test_env(provider, secret, model, work: Path, base: str = OPENROUTER) -> dict[str, str]`.
  - `Result(provider, ok: bool, line: str, seconds: float, cost: str)`, a dataclass.
  - `run_provider(provider, work, secrets: dict, models: dict, base=OPENROUTER, command=None) -> Result`.
  - `report(results, remaining) -> str`.
  - `main(argv, base=OPENROUTER, command=None) -> int`. `command` replaces the pytest
    command in tests, and `base` the OpenRouter URL.

- [ ] **Step 1: Write the failing tests** (`tests/test_live_run.py`)

Load the script as `tests/test_smoke_ci.py` loads `smoke_ci.py` (`_load`). Put
`ROOT / "scripts"` on `sys.path` first, so that its `import smoke_ci` resolves. The fakes:

```python
KEY = "sk-or-v1-0123456789abcdef0123456789abcdef"
TOKEN = "sk-ant-oat01-ABCDEFGHIJKLMNOPQRSTUVWXYZ_abcdefghij"

FAKE_PYTEST = r"""
import os, sys
from pathlib import Path
secret = os.environ.get("LADO_LIVE_API_KEY") or os.environ.get("LADO_LIVE_CLAUDE_OAUTH_TOKEN")
torn = secret[:10] + "\n  " + secret[10:]
print("env has OPENROUTER_API_KEY:", "OPENROUTER_API_KEY" in os.environ)
print("secret", secret, "torn", torn)
evidence = Path(os.environ["TMPDIR"], "lado-live-evidence", "t1")
evidence.mkdir(parents=True, exist_ok=True)
(evidence / "screen.txt").write_text(torn)
print(os.environ.get("FAKE_SUMMARY", "===== 3 passed in 1.00s ====="))
sys.exit(int(os.environ.get("FAKE_CODE", "0")))
"""


class KeyServer:
    """OpenRouter's GET /api/v1/key: `usages` are the successive `usage` answers (the last
    repeats); `status` other than 200 fails every read."""

    def __init__(self, usages, status=200):
        """http.server on 127.0.0.1:0; records each Authorization header."""
```

The tests:

- `test_the_pytest_command_is_a_live_cell_s_with_durations`: `pytest_command("kilo")` ==
  `["timeout", "--kill-after=30", "1500", "uv", "run", "pytest", "-m", "live", "-n0", "-v",
  "--durations=0", "-k", "kilo", "--ignore=tests/live/test_codex_login.py"]`.
- `test_claude_s_environment_has_the_token_and_no_endpoint`: with `OPENROUTER_API_KEY`,
  `CLAUDE_CODE_OAUTH_TOKEN` and `LADO_LIVE_ENDPOINT` set in the environment,
  `test_env("claude", TOKEN, CLAUDE_MODEL, work)` has `LADO_LIVE_CLAUDE_OAUTH_TOKEN`,
  `LADO_LIVE_CLAUDE_MODEL`, `TMPDIR` under `work`, and none of the three.
- `test_an_openrouter_cli_s_environment` (codex, kilo, opencode): the four endpoint
  variables; no `OPENROUTER_API_KEY`, no `LADO_LIVE_CLAUDE_OAUTH_TOKEN`.
- `test_the_models_are_live_yml_s`: `matrix_models(live.yml's text)` equals the
  provider → model of `yaml.safe_load(live.yml)["jobs"]["live"]["strategy"]["matrix"]["include"]`
  (PyYAML, as `tests/test_ci_workflow.py` reads the workflows).
- `test_a_token_file_others_can_read_is_not_read` (mode 644): reason names `644` and
  `chmod 600`; the token is "".
- `test_a_missing_or_empty_token_file_names_the_setup`: reason names `claude setup-token`
  and the path.
- `test_a_pasted_token_loses_its_line_end`: `TOKEN + "\r\n"`, mode 600 → `TOKEN`.
- `test_the_cost_is_the_usage_s_difference`: `KeyServer([1.000, 1.020, 1.027, 1.027])`.
  Claude is not a provider here, so run codex alone, with `wait=0`: the cost is `≈ $0.027`,
  and the server saw `Bearer <KEY>` each time.
- `test_an_unread_cost_is_unknown_and_the_result_stays`: `KeyServer([], status=500)`. The
  run passes (exit 0) and the cost is `unknown: HTTP 500`. Neither the report nor stdout
  holds `KEY`.
- `test_both_secrets_are_redacted_everywhere`: run claude and codex with `FAKE_PYTEST`
  (`command=[sys.executable, fake]`). Neither `KEY` nor `TOKEN`, whole or torn (`KEY[:10]`
  followed by `KEY[10:]`), is in captured stdout or stderr, nor in any file under `--out`.
  `<redacted>` is in `live-codex.log`. The log shows `env has OPENROUTER_API_KEY: False`.
  **Seen red first:** with `smoke_ci.redact` patched to do nothing, the test fails. Write
  that red line in the build report.
- `test_a_skip_is_red`: `FAKE_SUMMARY="=== 2 passed, 1 skipped in 1s ==="` → exit 1, the
  report's row is red.
- `test_a_killed_run_is_red_and_the_next_still_runs`: `FAKE_CODE=124`, `FAKE_SUMMARY=""` for
  the first provider only (switch by the `-k` value in argv). The first is red with
  `no summary`; the second runs and passes; exit 1.
- `test_without_a_token_claude_is_red_and_the_others_run`: no token file (`TOKEN_FILE`
  patched to a missing path). Claude's row names the setup; codex passes; exit 1; no pytest
  ran for claude.
- `test_claude_alone_needs_no_openrouter_key`: `OPENROUTER_API_KEY` unset, `PROVIDER=claude`
  → exit 0, and the key server got no request.
- `test_without_the_key_an_openrouter_cli_is_red`: names `OPENROUTER_API_KEY`.
- `test_an_unknown_provider_is_refused`: `main(["gemini"])` == 2, the list printed.
- `test_a_cli_off_its_pin_is_named`: a `--version` other than `PINS` is named in the report
  (patch the version probe).
- `test_the_script_imports_only_the_standard_library_and_smoke_ci`, as in
  `tests/test_smoke_ci.py`.

- [ ] **Step 2: Run them and see them fail**

Run: `uv run pytest tests/test_live_run.py -n0 -v`
Expected: FAIL, `FileNotFoundError` / no module `live_run`.

- [ ] **Step 3: Implement `scripts/live_run.py`**

Its docstring says what the command does (`docs/testing.md` has the rest). The core:

```python
def test_env(provider, secret, model, work, base=OPENROUTER):
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("OPENROUTER_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")
        and not k.startswith("LADO_LIVE_")
    }
    (work / "tmp").mkdir(parents=True, exist_ok=True)
    env["TMPDIR"] = str(work / "tmp")
    if provider == "claude":
        env["LADO_LIVE_CLAUDE_OAUTH_TOKEN"] = secret
        env["LADO_LIVE_CLAUDE_MODEL"] = model
    else:
        env["LADO_LIVE_ENDPOINT"] = base
        env["LADO_LIVE_API_KEY"] = secret
        env["LADO_LIVE_MODEL"] = model
        env["LADO_LIVE_IMAGE"] = "1"
    return env
```

`run_provider`:

1. Get the secret, or return a red `Result` with the reason (D4, no key).
2. `before = settled_usage(…, tries=1)`, for OpenRouter providers only.
3. `start = time.monotonic()`. Run `command or pytest_command(provider)` with
   `stdout=<work>/live-<provider>.log`, `stderr=STDOUT` and `env=test_env(…)`.
4. `after = settled_usage(…)`.
5. `smoke_ci.redact(work, secret)` for every secret in `secrets`.
6. `line = smoke_ci.summary(log)` and `ok = smoke_ci.passed(line, code)`.

`main`:

1. Parse the providers. An unknown one is exit 2.
2. `work = Path(tempfile.mkdtemp(prefix="lado-live-work-"))` (mkdtemp makes it 700).
3. `out = --out or tempfile.mkdtemp(prefix="lado-live-run-")`.
4. For each provider, print `<provider>: running…`, then `run_provider`, then
   `<provider>: <passed N | red: …> in m:ss`.
5. Redact again over `work`, then move `work`'s logs and `tmp/lado-live-evidence` into `out`.
6. Print the report and write `out/report.md`.
7. Exit 0 if every provider is ok.

`key_usage` uses `urllib.request` with `Authorization: Bearer <key>`, a 15 s timeout and
`json.load(...)["data"]`. Its error string is `HTTP <code>` or the exception's class name,
never the URL with the key nor the response body.

- [ ] **Step 4: Run them**

Run: `uv run pytest tests/test_live_run.py tests/test_smoke_ci.py -n0 -v`
Expected: all pass.

- [ ] **Step 5: The Makefile**

```make
test-live-local: ## the live tests here, one after another: Claude Code on the subscription token in ~/.config/lado-live, the others on OpenRouter (OPENROUTER_API_KEY); PROVIDER=... picks one
	uv run python scripts/live_run.py $(PROVIDER)
```

Add it to `.PHONY`. Check with `make help`.

- [ ] **Step 6: Commit**

```bash
git add scripts/live_run.py tests/test_live_run.py Makefile
git commit -m "One command runs the live tests here with their cost (LAD-323)"
```

### Task 4: The docs

**Files:**
- Modify: `docs/testing.md` (Live tests paragraphs at lines ~104–147, the smoke's `RUN_MCP`
  sentence at ~215, the live workflow section ~481–499, the layer 6 entry ~581–588)
- Modify: `tests/fake_endpoint.py:1-16` (docstring)
- Modify: `AGENTS.md` (the `make test-live` line only)

- [ ] **Step 1: `docs/testing.md`**
  - "with nobody's login" becomes: before its setup, each real CLI's test removes every
    credential-like variable by the rule of `real_clis.is_credential`, then sets what its
    provider's setup names. Say why a list of names lagged.
  - Replace the paragraph "No live test uses a Claude subscription. …" with Claude Code's
    subscription mode. It covers `LADO_LIVE_CLAUDE_OAUTH_TOKEN` and `LADO_LIVE_CLAUDE_MODEL`
    (the CLI gets the token as `CLAUDE_CODE_OAUTH_TOKEN`), and that it cannot be combined
    with `LADO_LIVE_ENDPOINT`. A `CLAUDE_CODE_OAUTH_TOKEN` or login found on the machine never
    turns it on. The model check accepts the dated id. Keep the sentences on what is still
    not proved: the keychain and the macOS graphical session, a token's refresh, a human's own
    `.claude.json`.
  - A new subsection, "A live run here before a merge":
    - the command and its report;
    - where the token lives, and the human's one-time setup (the three commands of the design
      doc, §6, word for word);
    - the cost measure and its caveat;
    - the rule (D15): when it runs, all four CLIs, the table in the pull request, a red run
      blocks until its cause is known, an outage rerun once, the subscription once per
      change, runs while debugging count toward the budget;
    - that `make test-live` stays the generic target.
  - The secrets: "the tests check that no agent config holds it" becomes the after-test check
    of both secrets over the test's homes.
  - The smoke's fakes: `RUN_MCP` starts at `list_agents` for `Anthropic` and
    `ChatCompletions`; Codex's turn always starts at the shell.
- [ ] **Step 2: `tests/fake_endpoint.py`'s docstring**, the same correction of `RUN_MCP`.
- [ ] **Step 3: `AGENTS.md`**: the line
  `make test-live          # uv run pytest -m live: real agent CLIs and models; PROVIDER=claude|codex|kilo|opencode`
  becomes
  `make test-live          # uv run pytest -m live: real CLIs and models; make test-live-local runs them here (docs/testing.md)`.
  Run `uv run pytest tests/test_agents_md.py -n0` (200 lines at most).
- [ ] **Step 4: Check**: `make lint > "$TMPDIR/lint.log" 2>&1; echo $?` → 0. Check that no doc
  names epic steps or `docs/epics/`: `git diff origin/main -- docs tests scripts AGENTS.md
  Makefile | grep -nE 'S[0-9]+\b|docs/epics'` finds nothing new.
- [ ] **Step 5: Commit**

```bash
git add docs/testing.md tests/fake_endpoint.py AGENTS.md
git commit -m "The docs say how and when the live tests run here (LAD-323)"
```

### Task 5: The run of all four, and the budget

- [ ] **Step 1: Prerequisite.** The human has made the token file (design doc, §6). Check
  `ls -l ~/.config/lado-live/claude-oauth-token` shows `-rw-------`, without reading the
  file. When it is missing, ask the supervisor and wait.
- [ ] **Step 2: Run** on the branch's head, from the worktree in LADO's container:
  `make test-live-local > "$TMPDIR/live-run.log" 2>&1; echo $?`. Expected: exit 0, 4 of 4
  green, no skip, at most 30 minutes.
- [ ] **Step 3: Check for leaks yourself.** Search the run's output folder and
  `$TMPDIR/live-run.log` for the key and the token. Read them into a shell variable, never
  echo them, and `grep -rlF` for them. Expected: nothing found.
- [ ] **Step 4: The budget.** `cost3` is the sum of the three OpenRouter costs. If
  `cost3 × 8 > 10 − (spent so far, debugging runs included)`, stop and tell the supervisor
  with the numbers: the human chooses between raising the ceiling, a smaller live set per
  change (recommended) and another model. Also stop when debugging runs passed $2.
- [ ] **Step 5: The build report** carries:
  - the report's table, the total time and cost, and the key's remaining limit;
  - every debugging run's cost;
  - the red-first lines of Task 1 Step 5 and Task 3's redaction test.

  The supervisor records the cost and the time in the task.

### Task 6: Regression

- [ ] `make lint` → 0.
- [ ] `make test` → green. Report the counts.
- [ ] `uv run pytest tests/test_live_run.py tests/test_real_clis.py tests/test_live_models.py tests/test_smoke_ci.py -n0` → green.
- [ ] `openspec validate live-run-on-demand --strict`, and the trial archive of the settings'
  Checks → green.
- [ ] CI on the pull request: `ci-ok` green, including the smoke on Linux and macOS. Each
  smoke test stays under 60 s by `--durations`; watch Kilo and OpenCode on macOS, which were
  at 50 s.

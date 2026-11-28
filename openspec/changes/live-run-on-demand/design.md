## Context

The live tests (`tests/live/`, marker `live`) run each real CLI on a real model. Each
provider is set up by its entry in `tests/live_models.SETUPS`, from `LADO_LIVE_ENDPOINT`,
`LADO_LIVE_API_KEY` and a model variable. `live.yml` runs them with OpenRouter's key, a
secret open to `main` and tags only, one cell per provider through
`scripts/smoke_ci.py live`. That cell redacts the key in its log and evidence and passes
only with a pass and no skip.

Facts checked for this design (2026-11-28, in LADO's container):

- The four CLIs are installed at their pins: Claude Code 2.1.295, Codex 0.162.0, Kilo 7.8.8,
  OpenCode 1.18.35.
- `OPENROUTER_API_KEY` is set. `GET https://openrouter.ai/api/v1/key` answers with `usage`
  (all-time spend in dollars), `limit` (5), `limit_remaining` and `limit_reset` (`weekly`).
- `live.yml`'s last green run (45818977106) took 2–3 minutes a cell with the install.
- The trial's report gives Codex, Kilo and OpenCode on `anthropic/claude-haiku-5.5` about
  $0.09 a run together.
- LADO's Claude provider takes `CLAUDE_CODE_OAUTH_TOKEN` as a subscription login
  (`providers/claude.py`, `TOKEN`).
- Tests run with `LADO_AGENT_ENV=inherit` (`tests/conftest.py`), so every agent of a test
  gets the test process's environment.

## Goals / Non-Goals

Goals: one command runs the live tests of one CLI or of all four, with Claude Code on the
human's subscription and the other three on OpenRouter. Its report gives result, time and
cost. The key and the token reach only the tests. A real CLI's test decides by a rule what
credentials its CLI sees. The docs promise only what the code does.

Non-goals: live runs in CI on pull requests, product code, new live tests, `RUN_MCP` for
Codex (proposal, Out of scope).

## Decisions

- D1. `scripts/live_run.py [<provider>...] [--out DIR]`, standard library only. It imports
  `redact`, `summary`, `passed`, `PINS` and `LIVE_LIMIT` from its sibling
  `scripts/smoke_ci.py` (run as a script, its folder is on `sys.path`). The Makefile target
  is `test-live-local: uv run python scripts/live_run.py $(PROVIDER)`. With no provider it
  runs `claude codex kilo opencode` in that order. An unknown provider is exit 2 with the
  list. Why: one rule of redaction and of a pass for CI's cells and the local run, and
  nothing of LADO imported, as for `smoke_ci.py`.
- D2. Per provider, one pytest run:
  `timeout --kill-after=30 <LIVE_LIMIT> uv run pytest -m live -n0 -v --durations=0 -k
  <provider> --ignore=tests/live/test_codex_login.py`. Its output goes to
  `<work>/live-<provider>.log` and is not echoed while it runs: the terminal gets one line
  per provider when it starts and one when it ends. Why: the same command as a CI cell, plus
  the durations. A raw stream would show secrets before redaction.
- D3. The environment of each pytest run is the command's own environment with these
  variables removed:
  - `OPENROUTER_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` and every `LADO_LIVE_*`;
  - for Claude Code: `LADO_LIVE_CLAUDE_OAUTH_TOKEN=<token>` and
    `LADO_LIVE_CLAUDE_MODEL=claude-haiku-5-5`, no endpoint variable;
  - for the others: `LADO_LIVE_ENDPOINT=https://openrouter.ai/api/v1`,
    `LADO_LIVE_API_KEY=<key>`, `LADO_LIVE_MODEL=<the provider's model of live.yml>` and
    `LADO_LIVE_IMAGE=1`;
  - and `TMPDIR=<work>/tmp`, so that `tempfile.gettempdir()` and the evidence folder
    (`real_clis.EVIDENCE`) are the run's own and not the shared `/tmp`.

  Why: the token goes under a name of the tests, not as `CLAUDE_CODE_OAUTH_TOKEN`. A
  `CLAUDE_CODE_OAUTH_TOKEN` that a developer has set in their own shell must not quietly turn
  `make test-live` into a subscription run (Explicit lookup). The CLI still gets it as
  `CLAUDE_CODE_OAUTH_TOKEN`, from the test's setup (D6).
- D4. The token file is `~/.config/lado-live/claude-oauth-token` (`Path.home()`). The command
  reads it only when Claude Code is to run.
  - Missing or empty: Claude Code is red with the three setup commands of `docs/testing.md`.
  - `st_mode & 0o077` not 0: Claude Code is red, naming the mode and `chmod 600 <path>`, and
    the file is not read.

  Surrounding whitespace is stripped. Nothing else is checked: a wrong token fails Claude's
  first test with its own error. Why: ssh's rule for a private key; outside every repository
  and `LADO_HOME`, as decided at the plan's gate (#642).
- D5. Models: Codex, Kilo and OpenCode take theirs from `live.yml`'s matrix, read by the regex
  `\{provider: (\w+), model: ([^}\s]+)\}` over its `include` lines. Claude Code takes
  `CLAUDE_MODEL = "claude-haiku-5-5"`, a constant of the script. A provider missing from the
  matrix is red, naming the file. Why: one source of the OpenRouter models (One source of
  truth). Haiku is the cheapest Claude model the live tests held on (the trial), and it uses
  the least of the subscription's limit, which the session's workers share.
- D6. `tests/live_models.py`: `CLAUDE_TOKEN = "LADO_LIVE_CLAUDE_OAUTH_TOKEN"`, and a
  `subscription()` that says whether it is set.
  - `endpoint_problem("claude")` with the token: a problem when `LADO_LIVE_ENDPOINT` is also
    set ("set one of …") or when `LADO_LIVE_CLAUDE_MODEL` is unset; otherwise None.
  - `_claude` with the token returns `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_MODEL`,
    `ANTHROPIC_DEFAULT_HAIKU_MODEL` (the model) and `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`,
    and no base URL.
  - Without the token, nothing changes.

  Each setup now returns every variable its CLI needs, its credential included. For Codex,
  Kilo and OpenCode that is `LADO_LIVE_API_KEY`, which their configs name by reference. Why:
  D7 removes the rest.
- D7. `tests/real_clis.py`: `clear_credentials(monkeypatch)` removes every variable of the rule
  in the spec: names holding `KEY`, `TOKEN`, `SECRET`, `PASSWORD`, `CREDENTIAL`, `AUTH`, or
  starting with `ANTHROPIC_`, `CLAUDE`, `OPENAI_`, `OPENROUTER_`, `CODEX_`, `OPENCODE`, `KILO`.
  `LOGIN_VARIABLES` is removed. The rule keeps `TEST_HOMES = ("CLAUDE_CONFIG_DIR",
  "CODEX_HOME")`: they name the test's own folders, which `tests/conftest.py`'s
  `claude_config` and `codex_home` set before the provider's fixture runs. They are
  isolation, not credentials. Two additions, found in the build: LADO's own `LADO_*` names stay
  (no CLI reads them, and LADO gives its agents some, a token among them in time), and git's
  environment config goes whole (`GIT_CONFIG_COUNT`, `GIT_CONFIG_KEY_<n>`,
  `GIT_CONFIG_VALUE_<n>`): the rule alone takes its keys and leaves a count that stops git.
  - `live_provider` calls its setup first, which reads the values from the environment and
    returns the variables to set. Then it clears, then it sets what the setup returned
    (`KILO_CONFIG` and `OPENCODE_CONFIG` among them).
  - `smoke_provider` clears where it now loops over `LOGIN_VARIABLES`, before it sets its own
    variables.

  Why: a rule does not lag behind a CLI's list of providers (proposal, option A). It also
  takes away an outer agent's `CLAUDE_CODE_*` session variables when the run is started from
  an agent's shell, as it will be in LADO's container.
- D8. Cost: before and after each OpenRouter provider's pytest, `GET
  https://openrouter.ai/api/v1/key` with the key as a Bearer header and a 15 s timeout. After
  the tests, it reads every 10 s until two reads agree, at most 6 times: the usage can lag
  behind the last request. The cost is `after - before`, printed with three decimals and a
  `≈`. The report adds once that it includes anything else the key spent meanwhile (the
  human chose that measure at the design). A failed read gives the cost `unknown: <reason>`;
  the reason never holds the key. The result stays the tests'. The report also gives the key's
  `limit_remaining` at the end. Claude Code's cost is `subscription`. Why: the CLIs do not
  hand out their responses' usage (proposal, Out of scope); a network blip must not turn a
  green run red.
- D9. The report: a table (provider, result `passed N` / `red: <pytest's summary or the
  reason>`, time in m:ss, cost), then the totals (time, OpenRouter cost, providers green of
  run), then a line per CLI whose `--version` is not its pin in `PINS` (`claude 2.1.296, CI's
  pin 2.1.295`). It goes to the terminal and to `<out>/report.md`. `<out>` is `--out`, else a
  new `mkdtemp(prefix="lado-live-run-")` folder. Logs and evidence are redacted (D10) and then
  moved into it, and its path is the report's last line. Exit 0 only when every provider is
  green. Why: the step's check needs the results, the cost and the time in one place; a
  version off its pin is named, not refused, as the run tests what the machine has.
- D10. Secrets: once each provider's pytest has ended, and before anything is printed or
  moved, `smoke_ci.redact(<work>, value)` runs for the key and the token. It also matches
  values torn by a window. The run's work folder is made with mode 700. The command never
  prints either value, nor `OPENROUTER_API_KEY`'s length or prefix. Why: the same rule as a
  CI cell's upload, now for two secrets.
- D11. `tests/real_clis.py`: `files_holding(folders, secrets) -> list[Path]` lists every file
  (no links) under the folders whose bytes hold any of the secrets. A `tests/live/conftest.py`
  autouse fixture checks after each live test, before `isolated`'s teardown removes the
  test's home: no file of `state.home()`, the test's `CLAUDE_CONFIG_DIR`, `CODEX_HOME` and
  `XDG_STATE_HOME` holds the key or the token, apart from `env.json` (the agent's
  environment for its window, removed once read, as today's check allows). It fails, naming
  the files. The narrower key check in `check_models` goes. `pytest_runtest_makereport`
  passes the token too, so the evidence is redacted at write time. A hit in LADO's own state
  (`lado.db`, logs) is a product defect: the developer stops and the human is asked. Why: one
  check for both secrets over all of a test's files, not one file kind.
- D12. `check_models` for Claude Code accepts a transcript model equal to the test's or to
  the test's followed by `-<digits>` (a dated id, `claude-haiku-5-5-20261015`), and still
  ignores `<synthetic>`. Why: on the subscription the API answers with the dated id of the
  alias the CLI sent. On OpenRouter it was the same string.
- D13. (b): `tests/fake_endpoint.py`'s docstring and `docs/testing.md` say that `RUN_MCP`
  starts at `list_agents` for the Anthropic and chat completions fakes, and that Codex's
  turn always starts at the shell. Why: no test sends `RUN_MCP` to Codex ("Only what is
  used").
- D14. Tests:
  - `tests/test_live_run.py` (unit) drives `live_run` against a fake pytest (a small script
    the test writes that prints the secrets, torn too, writes evidence under `$TMPDIR` and
    exits with a chosen summary) and a local fake of OpenRouter's key endpoint
    (`http.server` on 127.0.0.1). The OpenRouter base URL and the pytest command are
    parameters of `live_run.run_provider`, not variables.
  - `tests/test_real_clis.py` (unit) covers `clear_credentials` and `files_holding`.
  - `tests/test_live_models.py` covers the subscription setup.
  - The smoke test of (a) is seen red in the container first.
  - The leak tests are seen red first with redaction switched off on purpose (never
    committed).
- D15. The rule in `docs/testing.md`: run `make test-live-local` on the pull request's head
  in LADO's container, all four CLIs, before merging a change of `src/lado/providers/`,
  `hooks.py`, `mcp_server.py`, `mcp_stdio.py`, `agent_env.py`, `runtime.py` or
  `tests/live/`. Put the report's table in the pull request. A red run blocks the merge until
  its cause is known; a provider's outage is rerun once. Claude Code's subscription runs once
  per such change; runs while debugging count toward the budget too. Why: the human's
  answer at the design (#8958, point 5).

## Risks / Trade-offs

- Others spending on the same key during a run inflate its cost. The report says so (D8).
- The credential rule removes a variable a CLI needs that only looks like a credential
  (`SSH_AUTH_SOCK`, `XAUTHORITY`). Neither is used by the live or smoke paths. The rule's
  unit test lists what it keeps (`PATH`, `HOME`, `LANG`, `SSL_CERT_FILE`, `NODE_EXTRA_CA_CERTS`,
  `HTTPS_PROXY`). A new failure shows as a CLI's own error in the evidence.
- A run from LADO's container shares the subscription's limit with the session's workers.
  Haiku and one run per change keep it small.
- The usage read can lag beyond a minute. Then the cost is low, and the next provider's
  "before" includes the rest. The totals stay right.

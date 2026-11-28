## MODIFIED Requirements

### Requirement: Every provider's live tests run only on a remote endpoint

Each provider's live tests SHALL reach their model only at `LADO_LIVE_ENDPOINT` (no default),
with `LADO_LIVE_API_KEY` and a model variable, set up by the provider's entry in
`tests/live_models.py`; Claude Code's MAY instead use the token in
`LADO_LIVE_CLAUDE_OAUTH_TOKEN`. Without them a test SHALL skip, naming what to set. No live
test but `tests/live/test_codex_login.py` SHALL use a login or config found on the machine,
nor start or look for LM Studio or a LiteLLM proxy.

#### Scenario: No endpoint on a developer's machine

- **WHEN** `make test-live PROVIDER=kilo` runs with no `LADO_LIVE_ENDPOINT`
- **THEN** the tests skip with a reason naming the three variables

#### Scenario: An endpoint without its key

- **WHEN** `LADO_LIVE_ENDPOINT` is set and `LADO_LIVE_API_KEY` is not
- **THEN** the tests skip with a reason naming the key's variable

#### Scenario: Claude Code on the endpoint

- **WHEN** Claude Code's live test starts with `LADO_LIVE_ENDPOINT` ending in `/v1`
- **THEN** it has `ANTHROPIC_BASE_URL` without the `/v1`, the key as `ANTHROPIC_AUTH_TOKEN`, a
  `CLAUDE_CONFIG_DIR` of the test and no other login variable

#### Scenario: Claude Code on a subscription token

- **WHEN** Claude Code's live test starts with `LADO_LIVE_CLAUDE_OAUTH_TOKEN` and
  `LADO_LIVE_CLAUDE_MODEL` set and no `LADO_LIVE_ENDPOINT`
- **THEN** its CLI has the token as `CLAUDE_CODE_OAUTH_TOKEN`, the model as `ANTHROPIC_MODEL`,
  a `CLAUDE_CONFIG_DIR` of the test, and no `ANTHROPIC_BASE_URL` nor any other login variable

#### Scenario: Both an endpoint and a subscription token

- **WHEN** `LADO_LIVE_ENDPOINT` and `LADO_LIVE_CLAUDE_OAUTH_TOKEN` are both set
- **THEN** Claude Code's live tests skip, saying to set one of them

#### Scenario: A person's subscription is logged in

- **WHEN** the machine's Claude Code is logged in, or `CLAUDE_CODE_OAUTH_TOKEN` is set, and
  neither an endpoint nor `LADO_LIVE_CLAUDE_OAUTH_TOKEN` is set
- **THEN** Claude Code's live tests skip, and they do not use that login

#### Scenario: The agents ran on another model

- **WHEN** a Claude Code agent's transcript names a model other than the test's, or than the
  test's with a date after it
- **THEN** the test fails

## ADDED Requirements

### Requirement: One command runs the live tests on demand

`make test-live-local` (`scripts/live_run.py`) SHALL run the live tests of each provider named by `PROVIDER`, or of all four one after another, without `tests/live/test_codex_login.py`: Claude Code on the token in `~/.config/lado-live/claude-oauth-token` and model `claude-haiku-5-5`, the others on OpenRouter with `OPENROUTER_API_KEY` and their model of `live.yml`. It MUST exit 0 only when every provider's tests passed and none skipped.

#### Scenario: All four pass

- **WHEN** the command runs with no `PROVIDER` and every provider's live tests pass with no skip
- **THEN** it exits 0 and its report names, per provider, the result, the time and the
  OpenRouter cost (Claude Code: the subscription), and the totals

#### Scenario: A skip

- **WHEN** one provider's live tests pass but one of them skips
- **THEN** the report names that provider red and the command exits non-zero

#### Scenario: No token file

- **WHEN** Claude Code is to run and the token file is missing or empty
- **THEN** Claude Code is red with the steps that make the file, no Claude test runs, and the
  other providers still run

#### Scenario: A token file others can read

- **WHEN** the token file's mode gives any right to the group or others
- **THEN** the command does not read it, and Claude Code is red, naming the mode and `chmod 600`

#### Scenario: No OpenRouter key

- **WHEN** Codex, Kilo or OpenCode is to run and `OPENROUTER_API_KEY` is unset
- **THEN** that provider is red, naming the variable, and runs no test

#### Scenario: The cost cannot be read

- **WHEN** OpenRouter's key endpoint does not answer before or after a provider's tests
- **THEN** the report names that provider's cost as unknown with the reason, and the result
  stays the tests' own

### Requirement: The live run's secrets reach only the tests

`scripts/live_run.py` SHALL give the OpenRouter key and the subscription token only to the environment of the pytest process it starts, as `LADO_LIVE_API_KEY` and `LADO_LIVE_CLAUDE_OAUTH_TOKEN`, never `OPENROUTER_API_KEY` itself. It MUST replace either value with `<redacted>`, also where a window tore it, in its output and in every file it leaves, before it prints or keeps them.

#### Scenario: A test printed both secrets

- **WHEN** a provider's pytest output and a failed test's evidence hold the key and the token,
  whole or torn across lines
- **THEN** the command's output, report, logs and evidence hold `<redacted>` in their place

#### Scenario: A secret in an agent's files

- **WHEN** a live test ends and a file under its LADO home, an agent's config folder or the
  test's CLI homes holds the key or the token
- **THEN** the test fails, naming each such file

### Requirement: A real CLI gets only the credentials its test gives it

Before a smoke or live test sets up its CLI, it SHALL remove from its environment git's environment config (`GIT_CONFIG_COUNT` with its keys and values) and every variable whose name holds `KEY`, `TOKEN`, `SECRET`, `PASSWORD`, `CREDENTIAL` or `AUTH`, or starts with `ANTHROPIC_`, `CLAUDE`, `OPENAI_`, `OPENROUTER_`, `CODEX_`, `OPENCODE` or `KILO`, but the test's own `CLAUDE_CONFIG_DIR` and `CODEX_HOME` and LADO's own `LADO_*` names. Then it SHALL set only the variables its provider's setup names.

#### Scenario: A model provider's key in the machine's environment

- **WHEN** a smoke test of Kilo or OpenCode runs with `OPENROUTER_API_KEY` set
- **THEN** the CLI does not see it, and `test_each_clis_login_is_read_from_its_own_command`
  passes

#### Scenario: Run from inside an agent

- **WHEN** a live test runs from a Claude Code agent's shell, with `CLAUDE_CODE_*` variables of
  that agent set
- **THEN** the test's CLI has none of them but those its setup names

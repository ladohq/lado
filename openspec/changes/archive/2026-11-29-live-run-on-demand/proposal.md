Task: LAD-323

## Why

A change of how LADO talks to an agent CLI (its hooks, `lado mcp`, LADO's MCP tools, the
agent's environment) can break a path that only a real CLI on a real model shows. The live
tests (`tests/live/`) run that path, but today only `live.yml` runs them, weekly and by
hand on `main`: its key is a secret of the environment `live`, open to `main` and tags only.
So a pull request that changes the path merges without a live run, and a break shows up a
week later on `main`.

Running them by hand needs five variables set right, gives no cost, and puts Claude Code on
OpenRouter, while the maintainers want it on their own subscription. Two findings of the
smoke's review are left over too:

- (a) The smoke and live fixtures take a person's logins away with a fixed list of five
  names (`real_clis.LOGIN_VARIABLES`). `OPENROUTER_API_KEY` is not on it, and LADO's
  container has it, so Kilo and OpenCode find it there and take it for a login. Two smoke
  tests then fail in the container
  (`test_each_clis_login_is_read_from_its_own_command[kilo|opencode]`), and a live CLI can
  reach a paid model on the human's key. Root cause: a list of names to remove lags behind
  the variables the CLIs read, which grow with each CLI's providers.
- (b) `docs/testing.md` and `tests/fake_endpoint.py`'s docstring say the Codex fake
  (`Responses`) starts at `list_agents` on `RUN_MCP`. It has no such branch, and no test
  sends `RUN_MCP` to Codex.

Options weighed for the command:

- A (taken): a script of its own, `scripts/live_run.py` (`make test-live-local`). It reads
  the key and the token itself, runs each CLI's live tests one after another, measures the
  cost, redacts, and reports. It reuses `scripts/smoke_ci.py`'s redaction and pass rule.
  Long-term cost: one stdlib script of about 250 lines and its unit tests.
- B: a subcommand of `scripts/smoke_ci.py`. Fewer files, but that script is CI's cells, and
  a local command with its own files and report would make it the place of two jobs.
- C: `make test-live` reading the files itself. It is the generic target, used with any
  endpoint and without LADO's container, so it would gain a hidden fallback to a token file.

Options weighed for (a):

- A (taken): a rule instead of a list. Before its setup, a real CLI's test removes every
  variable whose name looks like a credential (`KEY`, `TOKEN`, `SECRET`, `PASSWORD`,
  `CREDENTIAL`, `AUTH` in it) or lies in an agent CLI's or model provider's namespace
  (`ANTHROPIC_`, `CLAUDE`, `OPENAI_`, `OPENROUTER_`, `CODEX_`, `OPENCODE`, `KILO`). Then it
  sets only what the provider's setup names. Long-term cost: a new CLI's variable outside
  the rule. That is rarer than a provider's new key, and the rule's unit test names it.
- B: add `OPENROUTER_API_KEY` to the list. It lags again with the next key (`GROQ_API_KEY`,
  `GEMINI_API_KEY`, …).
- C: build each CLI's environment from an allow-list. It is the strictest, but it loses what
  a CLI needs from the machine (proxies, certificates, mise's paths), and that loss shows as
  a different failure on each machine.

## What Changes

- `make test-live-local [PROVIDER=<cli>]` (`scripts/live_run.py`) runs the live tests of
  one CLI, or of all four one after another, in LADO's container or any machine with the CLIs:
  - Claude Code runs on the human's subscription, with a long-lived token from a file of
    mode 600, `~/.config/lado-live/claude-oauth-token`, on Haiku (`claude-haiku-5-5`).
  - Codex, Kilo and OpenCode run on OpenRouter with `OPENROUTER_API_KEY`, each on its model
    of `live.yml`'s matrix.
  - The report gives each CLI's result, time and OpenRouter cost (the key's usage before and
    after), and the totals.
  - The run is green only when every CLI's tests passed and none skipped.
  - The key and the token reach only the tests' processes, and no output, log or evidence
    the run leaves holds either.
- `tests/live_models.py`: Claude Code's setup has a subscription mode,
  `LADO_LIVE_CLAUDE_OAUTH_TOKEN`, given to the CLI as `CLAUDE_CODE_OAUTH_TOKEN`. The model
  check accepts a dated model id of the test's model.
- `tests/real_clis.py`: the rule of (a), used by the smoke and live fixtures, in place of
  `LOGIN_VARIABLES`. A helper finds a secret in any file under given folders. Each live test
  fails when the key or the token is in a file of LADO's home, an agent's config or the
  test's CLI homes. A failed test's evidence has the token redacted as well as the key.
- `docs/testing.md`: the command, the human's one-time token setup, and the rule for when
  it runs: before merging a change of how LADO talks to a CLI. The subscription paragraph is
  replaced. (b): the docs and the docstring say what the Codex fake does.
- `AGENTS.md`'s `make test-live` line names the local command.

## Scope

- `scripts/live_run.py`, its unit tests, the Makefile target.
- `tests/live_models.py`, `tests/real_clis.py`, `tests/live/conftest.py`,
  `tests/live/test_live.py` (the model check and the secrets check),
  `tests/smoke/conftest.py`, and their unit tests.
- `tests/fake_endpoint.py`'s docstring, `docs/testing.md`, `AGENTS.md` (one line edited, no
  line added: the file is at its 200).
- One run of all four CLIs from LADO's container on the pull request's branch, with its
  cost and time in the build report.

## Out of scope

- Live runs in CI on pull requests: the `live` environment's key policy is the
  repository's secrets policy, the human's call.
- Any change of the product's code (`src/`): a product defect found on the way (e.g. a
  secret in LADO's state) is asked of the human first.
- New live tests beyond what the subscription mode needs.
- A `RUN_MCP` branch in `Responses`: no test needs it ("Only what is used"). The docs follow
  the code.
- A cheaper model than `live.yml`'s for the three OpenRouter CLIs: Haiku 5.5 is the
  cheapest whose tool calls held in the trial
  (`docs/superpowers/reports/2026-11-11-live-model-several-hosts-trial.md`).
- An exact cost per request: the CLIs do not hand out the usage of their responses, so the
  key's usage is the measure.
- CHANGELOG and a version bump: nothing a user of LADO sees changes.

## Impact

- New: `scripts/live_run.py`, `tests/test_live_run.py`, the target `test-live-local`.
- Changed: `tests/live_models.py`, `tests/real_clis.py`, `tests/live/conftest.py`,
  `tests/live/test_live.py`, `tests/smoke/conftest.py`, `tests/test_live_models.py`,
  `tests/test_real_clis.py` (new), `tests/fake_endpoint.py`, `docs/testing.md`,
  `AGENTS.md`, `Makefile`.
- CI: no workflow changes. `live.yml` keeps its endpoint mode, and its Claude cell stays on
  OpenRouter. The smoke's fixture now removes more variables, which CI does not set anyway.

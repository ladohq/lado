# continuous-integration Specification

## Purpose
What LADO's CI on GitHub runs and when: the tests in shards, one required check `ci-ok`
that stands for the whole run, the smoke only where it can concern a change, and which
runs a newer one cancels.

## Requirements

### Requirement: One required check ci-ok

CI SHALL end every run with a job `ci-ok` that needs every other job of
`.github/workflows/ci.yml`, runs whatever their results (`if: always()`), and fails
unless each needed job succeeded; the only needed job it MAY see skipped is the smoke,
and only when the job `changes` said the smoke is not needed. The ruleset of `main`
requires `ci-ok` and no other check.

#### Scenario: A shard fails

- **WHEN** an integration shard fails on a pull request
- **THEN** `ci-ok` runs, fails and names that job, and the pull request cannot merge

#### Scenario: The smoke is skipped by its filter

- **WHEN** a pull request changes only files under `web/` and `docs/`
- **THEN** the smoke is skipped and `ci-ok` passes when every other job succeeded

#### Scenario: The smoke is skipped although it was needed

- **WHEN** the job `changes` said the smoke is needed and the smoke is skipped or cancelled
- **THEN** `ci-ok` fails

#### Scenario: A job is added without ci-ok needing it

- **WHEN** ci.yml has a job that `ci-ok` does not list in `needs`
- **THEN** the unit tests fail and name the job

#### Scenario: ci-ok loses if always()

- **WHEN** the job `ci-ok` has no `if: always()`
- **THEN** the unit tests fail

### Requirement: The smoke runs where it can concern the change

The smoke jobs SHALL run on every push to `main`, on the daily schedule, on manual
dispatch, and on every pull request except one whose every changed file is under a path
of the skip list: `web/`, `docs/`, `openspec/`, `tests/ui/`, `tests/js/`, `README.md`,
`CHANGELOG.md`, `AGENTS.md`, `BACKLOG.md`, `ROADMAP.md`, `SECURITY.md`,
`.github/dependabot.yml`.

#### Scenario: A pull request that changes LADO's code

- **WHEN** a pull request changes `src/lado/runtime.py` and `docs/design/ui.md`
- **THEN** the smoke runs on Linux and macOS for every provider

#### Scenario: A pull request of the web UI only

- **WHEN** every file a pull request changes is under `web/` or `tests/ui/`
- **THEN** the smoke is skipped and every other job runs

#### Scenario: A new top-level file

- **WHEN** a pull request adds a file that matches no path of the list
- **THEN** the smoke runs

#### Scenario: The daily run

- **WHEN** the schedule starts CI on `main`
- **THEN** every job runs, the smoke included

### Requirement: The smoke's skip list holds no path of code

The smoke MUST be skipped by a condition on its job, never by
filtering the workflow's triggers. No path of the skip list MAY be or contain `src/`,
`scripts/`, `tests/` (but `tests/ui/` and `tests/js/`), `docker/`, `pyproject.toml`,
`uv.lock` or `.github/workflows/`.

#### Scenario: The list gains a path the smoke runs

- **WHEN** someone adds `scripts/` or `tests/integration/` to the skip list in ci.yml
- **THEN** the unit tests fail

#### Scenario: The list gains the image's folder

- **WHEN** someone adds `docker/` to the skip list in ci.yml
- **THEN** the unit tests fail

### Requirement: Only a pull request's superseded runs are cancelled

A new run of a pull request SHALL cancel that pull request's older run still in progress;
a run of any other event (a push to `main`, the schedule, a manual dispatch) MUST never be
cancelled by another run.

#### Scenario: Two pushes to a pull request

- **WHEN** a second push to a pull request starts CI while the first run is in progress
- **THEN** the first run is cancelled and the second one decides `ci-ok`

#### Scenario: Two merges to main in a row

- **WHEN** two pushes to `main` start CI one minute apart
- **THEN** both runs go to their end

### Requirement: CI builds and smoke-tests LADO's image on amd64 and arm64

CI SHALL have a job `container`, two cells per architecture on GitHub's native runners
(`ubuntu-24.04` for amd64, `ubuntu-24.04-arm` for arm64), each of which builds the web UI's
bundle and the wheel from the run's code, builds `docker/Dockerfile` from that wheel, and
runs its shard (`--shard K/2`) of the container tests (`tests/container/`, marker
`container`) that are not boundary tests (marker `boundary`, run by the job `boundary`)
against the image.

#### Scenario: A pull request breaks LADO in the container

- **WHEN** a pull request makes `lado doctor` print a `[FAIL]` in the image
- **THEN** the container cell holding that test fails on both architectures, and `ci-ok`
  fails and names it

#### Scenario: Every container test in one shard

- **WHEN** the container cells of one architecture run with `--shard 1/2` and `--shard 2/2`
- **THEN** each container test that is not a boundary test runs in exactly one of them

#### Scenario: The boundary tests run once

- **WHEN** a CI run's container and boundary jobs end
- **THEN** each boundary test ran in the job `boundary` only

### Requirement: The container job runs on every CI run and publishes nothing

The job `container` SHALL run on
every CI run, with no condition on the changed files, SHALL publish no image, and `ci-ok`
SHALL need it.

#### Scenario: A pull request of the docs only

- **WHEN** every file a pull request changes is under `docs/`
- **THEN** the smoke is skipped, and the container job still runs

#### Scenario: Nothing is pushed

- **WHEN** the container job runs
- **THEN** it logs in to no registry and pushes no image

### Requirement: A container cell passes only with a pass and no skip

A cell of the job `container` SHALL pass only when pytest exits 0 and its summary has a
pass and no skip, the smoke cell's rule; a failing cell SHALL keep the containers' logs and
LADO's log as an artifact.

#### Scenario: Docker is missing on the runner

- **WHEN** the container tests skip because no `docker` runs
- **THEN** the cell fails

### Requirement: A smoke cell retries an install whose CLI does not run

A smoke cell (`scripts/smoke_ci.py run <provider> <out>`) SHALL install its provider's
CLI in up to three attempts, an attempt being `npm install` of the pinned package and then
the CLI's `--version`, which succeeds only when both exit 0. After a failed attempt but
the last it SHALL print a GitHub warning annotation naming the provider and the attempt,
uninstall the package and try again. After the third failed attempt the cell SHALL fail
and run no test.

#### Scenario: npm dropped the CLI's binary once
- **WHEN** the first install exits 0 but the CLI's `--version` fails, and the second
  attempt works
- **THEN** the cell runs its smoke tests, and its log has one `::warning::` line for
  attempt 1 of 3 and one uninstall before the second install

#### Scenario: The install fails once
- **WHEN** the first `npm install` exits non-zero and the second attempt works
- **THEN** the cell runs its smoke tests after one warning and one uninstall

#### Scenario: The CLI never runs
- **WHEN** the CLI's `--version` fails after each of three installs
- **THEN** the cell fails with `<cli> --version failed after the install` and runs no
  test

#### Scenario: The install works at once
- **WHEN** the first attempt works
- **THEN** the cell installs once, uninstalls nothing and prints no warning

### Requirement: A run whose jobs got no runner is rerun once

When a CI run completes with `failure` on its first attempt, the workflow
`.github/workflows/ci-rerun.yml` SHALL rerun the run's failed jobs once if and only if
every job that did not succeed, `ci-ok` aside, was cancelled without a runner with
GitHub's annotation "was not acquired by Runner", and no newer CI run of the same pull
request exists; it SHALL print why it reruns or does not.

#### Scenario: A macOS cell got no runner on main

- **WHEN** a push to `main` ends with the smoke cell `smoke macos-latest opencode`
  cancelled with no step, no runner and the annotation "was not acquired by Runner", every
  other job but `ci-ok` succeeded
- **THEN** the run's failed jobs are rerun once and the run's second attempt decides
  `ci-ok`

#### Scenario: A real failure beside a runner-less cell

- **WHEN** a run has a cell cancelled without a runner and a unit job that failed
- **THEN** nothing is rerun

#### Scenario: The second attempt fails the same way

- **WHEN** the rerun attempt again has a cell that got no runner
- **THEN** nothing is rerun; the run stays red for the Review trap's manual reruns

#### Scenario: A superseded run

- **WHEN** a pull request's run was cancelled because a newer push started a new run
- **THEN** nothing is rerun

#### Scenario: A newer run of the same pull request

- **WHEN** a pull request's run failed only by a runner-less cell, and a newer CI run of
  that pull request exists
- **THEN** nothing is rerun, so the newer run is not cancelled by the old one's rerun

### Requirement: The rerun workflow runs no code of the pull request

The workflow `.github/workflows/ci-rerun.yml` MUST NOT check out or run a pull request's
code, and SHALL hold no permission beyond `actions: write`, `checks: read` and
`contents: read`.

#### Scenario: A pull request changes the rerun script

- **WHEN** a pull request changes `scripts/ci_rerun.py` and its CI run fails
- **THEN** the rerun workflow runs the script of `main`, not the pull request's

### Requirement: Live tests run weekly and by hand outside ci-ok

The workflow `.github/workflows/live.yml` SHALL run the live tests on a weekly schedule and on
manual dispatch, a cell per provider of LADO, each with its model, on Linux, and on no other
event. A cell's model MUST be served on OpenRouter by more than one host and declare tools and
images. The workflow MUST NOT be part of `.github/workflows/ci.yml`, so that `ci-ok` never depends on it,
and two of its runs MUST NOT run at once.

#### Scenario: The weekly run

- **WHEN** the schedule starts the workflow on `main`
- **THEN** each cell runs its provider's live tests against its cloud model

#### Scenario: A red live run does not block a merge

- **WHEN** a cell of the live workflow fails
- **THEN** `ci-ok` of every pull request is unchanged, and GitHub mails the run's failure

#### Scenario: A provider without a cell

- **WHEN** LADO gains a provider and `live.yml`'s matrix lacks it
- **THEN** the unit tests fail

#### Scenario: A trigger is added

- **WHEN** `live.yml` gains a `pull_request`, `pull_request_target` or `push` trigger
- **THEN** the unit tests fail

#### Scenario: A second run while one is going

- **WHEN** the workflow is dispatched while its scheduled run is in progress
- **THEN** the second waits, and neither is cancelled

#### Scenario: A model with one host

- **WHEN** a cell's model is chosen and OpenRouter serves a candidate from one host only
- **THEN** that candidate is not taken, however cheap, as its host's quota can fail every run

### Requirement: The live key reaches only main and tags

The key of the live tests SHALL be a secret of the GitHub environment `live`, whose deployment
rule admits only the branch `main` and tags `v*`, and only the live workflow's cell job MAY name
that environment. The key MUST reach only the step that runs the tests; the job's token SHALL
hold no permission beyond `contents: read`, and the checkout MUST keep no credentials.

#### Scenario: A dispatch on another branch

- **WHEN** someone dispatches the live workflow on a branch other than `main`
- **THEN** GitHub refuses the environment and the job gets no key

#### Scenario: A pull request changes the workflow

- **WHEN** a pull request adds a trigger to `live.yml` or names the secret in `ci.yml`
- **THEN** the unit tests fail, and a run of the pull request's ref gets no secret of `live`

### Requirement: A live cell passes only with a pass and no skip

A live cell (`scripts/smoke_ci.py live <provider> <out>`) SHALL install its provider's CLI at
its pin as a smoke cell does, run that provider's live tests without
`tests/live/test_codex_login.py`, and pass only when pytest exits 0 and its summary has a pass
and no skip.

#### Scenario: The key is missing

- **WHEN** the environment gives no key and the live tests skip
- **THEN** the cell fails

#### Scenario: The image test skips

- **WHEN** `LADO_LIVE_IMAGE` is unset and the image test skips
- **THEN** the cell fails

#### Scenario: A test meant for some providers only

- **WHEN** a live test is meant for Claude Code and Codex only, as
  `test_an_agent_pushes_through_a_saved_git_server`
- **THEN** it is not collected for OpenCode and Kilo, and their cells pass with their other
  tests passed and none skipped

### Requirement: What a live cell uploads holds no key

A live cell SHALL write everything outside its output folder while the tests run, and only then
replace the value of `LADO_LIVE_API_KEY` in every file by `<redacted>` and move the files into
the output folder; the output folder MUST hold no file before that replacement. The workflow
SHALL upload the output folder whether the cell passed or not.

#### Scenario: An agent printed its environment

- **WHEN** a failed test's evidence and the pytest log hold the key's value
- **THEN** the uploaded folder holds `<redacted>` in its place

#### Scenario: A window wrapped the key

- **WHEN** an agent's screen or the pytest log holds the key's value with spaces, line ends or a
  CLI's frame between its characters
- **THEN** the uploaded folder and the job's log hold `<redacted>` in its place

#### Scenario: Evidence with a dangling link

- **WHEN** a red cell's evidence holds a link to a file that does not exist
- **THEN** the cell's log and the rest of the evidence are uploaded

#### Scenario: The job is killed during the tests

- **WHEN** the job reaches its timeout, or the script crashes, while pytest runs
- **THEN** the output folder is empty, and the upload sends nothing

#### Scenario: The tests hang

- **WHEN** pytest is still running after the cell's own limit, shorter than the job's timeout
- **THEN** pytest is ended, the cell is red, and its redacted log and the evidence of the tests
  that ended before it are uploaded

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

### Requirement: A release candidate's live check is the live workflow

The release's live step SHALL be a run of the live workflow with every cell green whose head commit
is the release candidate's; a `make test-live` without the endpoint's variables MUST NOT count as
that check.

#### Scenario: The live step of a release candidate

- **WHEN** the commit `Release candidate X.Y.ZrcN` is on `main`
- **THEN** `gh workflow run live.yml` runs before the tag is pushed, `gh run list --workflow
  live.yml` shows that commit's SHA on the run, and a red cell is rerun by the flaky rule of the
  checks

#### Scenario: A run of another commit

- **WHEN** the last green run's SHA is not the release candidate's
- **THEN** the step is not done

### Requirement: The web UI's checks run beside the browser tests

CI SHALL have a job `web` that runs `make dist` (the web UI's stale-types check, type
check, unit tests and build, and the bundle in both the sdist and the wheel) and the Node
tests (`node --test tests/js/*.test.mjs`), on every run, needed by `ci-ok`; no UI job
SHALL wait for it.

#### Scenario: A vitest test fails

- **WHEN** a pull request breaks a test of `web/src/`
- **THEN** the job `web` fails, the UI jobs run their browser tests to their end, and
  `ci-ok` fails and names `web`

#### Scenario: A Node test of the plugin fails

- **WHEN** a pull request breaks a test of `tests/js/`
- **THEN** the job `web` fails and `ci-ok` fails

### Requirement: Every CI job has a time limit

Every job of `.github/workflows/ci.yml` SHALL set `timeout-minutes`, so a job that hangs
ends red within its limit instead of GitHub's six hours.

#### Scenario: A job without a limit

- **WHEN** a job of ci.yml has no `timeout-minutes`
- **THEN** the unit tests fail and name the job

#### Scenario: A mirror hangs

- **WHEN** a UI job's browser setup hangs on an apt mirror
- **THEN** the job ends red within 25 minutes, and `ci-ok` fails

### Requirement: The UI jobs take the browser from a cache saved by main

A UI job SHALL restore Chromium and the `.deb` files Playwright's `--with-deps` downloads
from a GitHub cache keyed by Playwright's version and the runner image's version. On a hit
it SHALL install them with `dpkg` and Chromium without `--with-deps`, asking no apt mirror;
on a miss it SHALL run `playwright install --with-deps chromium` with apt retries and a
network timeout. Only a run not of a pull request SHALL save the cache.

#### Scenario: A pull request after main saved the cache

- **WHEN** a pull request's UI job starts and main's run saved the cache for the same
  Playwright and runner image
- **THEN** the job installs the cached packages and Chromium, its log has no
  `apt-get update`, and it saves nothing

#### Scenario: Playwright is upgraded

- **WHEN** a pull request changes Playwright's version in `uv.lock`
- **THEN** its UI jobs miss the cache and install with `--with-deps` as before, and the
  push to main after its merge saves the new cache

#### Scenario: The runner image is updated

- **WHEN** GitHub rolls out a new runner image version
- **THEN** the key misses, the packages are installed with `--with-deps`, and the next
  run outside a pull request saves them for that image

### Requirement: The run's code changes only the image's last layers

A CI cell `container (<arch>)` SHALL test an image built from the run's own wheel, and
`docker/Dockerfile` SHALL copy and install that wheel after every agent CLI and openspec,
so a build that reuses earlier layers (a developer's own Docker) rebuilds only the layers
from the wheel on.

#### Scenario: A pull request's wheel in the image

- **WHEN** a pull request changes LADO's version
- **THEN** `lado --version` in the tested image is the pull request's version

#### Scenario: The wheel's layer moves up

- **WHEN** someone puts the wheel's `COPY` before an agent CLI's install in the Dockerfile
- **THEN** the unit tests fail

### Requirement: The release image is built without a cache

`.github/workflows/release.yml` MUST build the published image from nothing, reading no
cache that CI writes: no `cache-from`, `cache-to` or `type=gha` in it.

#### Scenario: A cache in the release

- **WHEN** someone adds `--cache-from type=gha` to the release's build
- **THEN** the unit tests fail

### Requirement: The container cells build the image without a layer cache

A CI cell `container (<arch>)` SHALL build LADO's image with a plain `make docker` on the
runner's own Docker, on every event, and MUST NOT read or write a layer cache: the job
`container` in `.github/workflows/ci.yml` has no BuildKit builder of its own
(`docker/setup-buildx-action`), no `crazy-max/ghaction-github-runtime`, and no
`type=gha`, `cache-from`, `cache-to` or `--builder`.

#### Scenario: A pull request's container cell

- **WHEN** a pull request's run reaches the step `Image` of a container cell
- **THEN** it runs `make docker` and `docker history lado:local`, builds every layer from
  nothing, and writes no entry to the Actions cache

#### Scenario: A layer cache comes back into the job

- **WHEN** someone adds `--cache-from type=gha` or `docker/setup-buildx-action` to the job
  `container`
- **THEN** the unit tests fail

### Requirement: A hung UI test fails and names itself

Each UI test (marker `ui`, under `tests/ui/`) SHALL have a time limit of 120 s, its
fixtures included, set in one place for `make test-ui` and CI alike; a test past it MUST
fail, named, with its process's thread stacks in the log, while the run goes on. The
pytest step of a CI job `ui` SHALL have a `timeout-minutes` under its job's, so a hang
outside a test ends the step with its log and the junit upload kept.

#### Scenario: A UI test hangs in CI on its page

- **WHEN** a UI test of shard 1 waits forever inside Playwright
- **THEN** after 120 s it fails, the shard's other tests run, the job's log and its junit
  report name that test, and the log holds the stacks of its process's threads
  (Playwright's event loop, not the test's line)

#### Scenario: A UI test hangs in plain Python

- **WHEN** a UI test waits forever outside Playwright (a sleep, a process)
- **THEN** it fails the same way, and the stacks in the log show the test's line

#### Scenario: The pytest step hangs outside a test

- **WHEN** the pytest step of `ui (2)` hangs outside any test
- **THEN** the step ends red after 12 minutes, its log is kept, and the junit upload runs

#### Scenario: A UI test without the limit

- **WHEN** a test under `tests/ui/` is collected without the time limit
- **THEN** the unit tests fail

#### Scenario: The step's limit goes

- **WHEN** the pytest step of the job `ui` has no `timeout-minutes`, or one not under the
  job's
- **THEN** the unit tests fail

### Requirement: A smoke cell runs its tests on three workers

A smoke cell (`scripts/smoke_ci.py run <provider> <out>`) SHALL run its provider's smoke
tests with `uv run pytest -m smoke -n 3 --dist worksteal -v -k <provider>`, on every system
it runs on, with the same pass rule as a serial run. `make test-smoke` SHALL keep running
the smoke tests serially (`-n0`).

#### Scenario: A cell in CI

- **WHEN** the cell `smoke macos-latest claude` runs
- **THEN** its tests run on three pytest-xdist workers, and a worker that ends its share
  takes tests still queued for another

#### Scenario: The same tests as before

- **WHEN** a pull request's run needs the smoke
- **THEN** each cell runs the same tests as a serial run, and passes only on pytest's exit
  0 with a test passed and none skipped

#### Scenario: Run by hand

- **WHEN** a person runs `make test-smoke PROVIDER=kilo`
- **THEN** the tests run one at a time

### Requirement: The live flow test crosses a human gate

The live tests SHALL, with every provider of `live.yml`'s matrix, take a flow run through a
human's answer at an approval gate between two steps of the same worker: the test MUST answer
the gate as the human with a comment, and MUST check that the real agent then got the next
step as a message from LADO, did it and reported its outcome, using a word that only the
human's comment names.

#### Scenario: The human approves with a comment

- **WHEN** the run's worker has reported its first step and the human approves the gate with
  a comment naming a word
- **THEN** the worker gets the next step as a message from LADO, writes that word into a file
  on the run's branch and reports, and the run ends

#### Scenario: The step after the gate never reaches the agent

- **WHEN** a provider's agent does not take the message that carries the step after the gate
- **THEN** that provider's live cell fails waiting for the run to end

### Requirement: The smoke gives a CLI's list of models a minute

Every smoke test SHALL give a CLI's list command 60 s (`base.MODEL_LIST_TIMEOUT`) instead of
the users' 15 s, and SHALL still fail when a session that should be checked starts with the
warning that LADO cannot check its model.

#### Scenario: A slow list on a loaded runner

- **WHEN** `kilo models` takes 20 s in the cell `smoke macos-latest kilo`
- **THEN** `test_the_session_s_model_reaches_the_cli[kilo]` starts its session with no warning
  about the model and passes

#### Scenario: A list that never answers

- **WHEN** `kilo models` does not answer within 60 s in a smoke test that starts a session with
  a model
- **THEN** the session starts with the warning that `kilo models` timed out after 60 s, and the
  test fails naming it

#### Scenario: Users keep their limit

- **WHEN** a user starts a session with a model outside the tests
- **THEN** the CLI's list command has 15 s, as before

### Requirement: The smoke proves each CLI's hooks and LADO's tools

For each provider's real CLI the smoke MUST fail when the CLI's hooks do not reach LADO, or when a LADO tool the CLI calls through `lado mcp` is not offered, not called, answers with an error, or does not change LADO's state. A CLI's smoke SHALL call `list_agents` and check that its answer names the supervisor, then `send_message` to the human and check the message in LADO's database.

#### Scenario: A CLI's tool turn
- **WHEN** a provider's smoke runs its scripted turn on its fake model server
- **THEN** the CLI ran the shell tool, `list_agents` answered with no error and named the
  supervisor, and LADO holds a message from the supervisor to the human with the scripted
  summary

#### Scenario: LADO's tool answers with an error
- **WHEN** `lado mcp` answers the CLI's call of `list_agents` with an error
- **THEN** that provider's smoke fails

#### Scenario: The write does not land
- **WHEN** the CLI's call of `send_message` leaves no message from the supervisor in LADO's
  database
- **THEN** that provider's smoke fails

#### Scenario: A CLI's hook does not reach LADO
- **WHEN** the CLI's session-start, prompt-submit or turn-end hook (or plugin event) records
  nothing in LADO
- **THEN** that provider's smoke fails, never skips

### Requirement: A smoke cell's log shows each test's own time

A smoke cell (`scripts/smoke_ci.py run <provider> <out>`) SHALL run its tests with pytest's `--durations=0`, so the cell's log names how long each test took on its own.

#### Scenario: A cell's log
- **WHEN** a smoke cell's tests have run
- **THEN** its log `<out>/smoke-<provider>.log` holds pytest's table of slowest durations
  with every test of the cell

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

### Requirement: The smoke gives a CLI's login status a minute

Every smoke test SHALL give a CLI's login status command 60 s (`base.LOGIN_TIMEOUT`) instead
of the users' 10 s, and SHALL still fail when a login it expects is read as `unknown`.

#### Scenario: A slow status command on a loaded runner

- **WHEN** `kilo auth list` takes 20 s in the cell `smoke macos-latest kilo`
- **THEN** `test_each_clis_login_is_read_from_its_own_command[kilo]` reads the login as `yes`
  and passes

#### Scenario: A status command that never answers

- **WHEN** `kilo auth list` does not answer within 60 s in that test
- **THEN** the login is `unknown` with "`kilo auth list` timed out after 60 s", and the test
  fails

#### Scenario: Users keep their limit

- **WHEN** LADO reads a CLI's login outside the tests
- **THEN** the CLI's status command has 10 s, as before

### Requirement: The smoke gives OpenCode its plugin package ahead

Every OpenCode smoke test SHALL start with its config folder (`<home>/.config/opencode`)
holding `@opencode-ai/plugin` of the installed OpenCode's version, as plain npm installs it
(`package.json`, `package-lock.json`, `node_modules`), installed at most once per pytest worker
and copied into each test's home, and SHALL fail with npm's output when that install fails.

#### Scenario: Three OpenCode tests at once on a runner

- **WHEN** the cell `smoke ubuntu-latest opencode` runs its tests on three workers
- **THEN** each test's OpenCode finds the package in its config folder, draws its TUI within
  seconds, and the supervisor gives its first sign within LADO's 45 s

#### Scenario: The package of the installed version

- **WHEN** the installed OpenCode is 1.18.35
- **THEN** the copied folder holds `@opencode-ai/plugin` 1.18.35

#### Scenario: npm cannot install it

- **WHEN** the npm install of the package fails
- **THEN** the OpenCode smoke test fails with npm's output, and is neither skipped nor run
  without the package

#### Scenario: Other providers

- **WHEN** a smoke test of Kilo, Claude Code or Codex starts
- **THEN** its home gets no such folder

### Requirement: The live tests give OpenCode its plugin package ahead

Every OpenCode live test SHALL start with its config folder (`<home>/.config/opencode`)
holding `@opencode-ai/plugin` of the installed OpenCode's version, as plain npm installs it
(`package.json`, `package-lock.json`, `node_modules`), from the same fixture as the smoke,
installed at most once per pytest worker and copied into each test's home, and SHALL fail with
npm's output when that install fails.

#### Scenario: The live cell of OpenCode

- **WHEN** the cell `live opencode` runs its 5 tests, each in a home of its own
- **THEN** each test's OpenCode finds the package in its config folder, draws its TUI within
  seconds, and the supervisor is idle within the test's 60 s

#### Scenario: npm cannot install it

- **WHEN** the npm install of the package fails in a live run
- **THEN** the OpenCode live test fails with npm's output, and is neither skipped nor run
  without the package

#### Scenario: Other providers

- **WHEN** a live test of Kilo, Claude Code or Codex starts
- **THEN** its home gets no such folder

### Requirement: A live test checks what LADO did, and of the model's words only the fact asked

A live test SHALL check LADO's state exactly (the agents, windows, worktrees, branches, messages and processes it made or removed), and SHALL check a model's reply only for the fact the test asked it to carry, a name as a word or the start of a word, case aside, waited for among all of that model's replies to the recipient, never as the one exact first reply.

#### Scenario: The model acts before it reads the message
- **WHEN** in the live spawn test a supervisor first spawns a stray worker from the
  notification line and replies about it, then reads the message, spawns `w1` and replies
  naming `w1`
- **THEN** the test passes when the server started `w1` within the limit on the session's
  record and `w1` answered `READY`

#### Scenario: The model misspells its one-word reply
- **WHEN** in a live finish test the supervisor replies `discarted` after the finish removed
  the worker's window, worktree and branch
- **THEN** the test passes

#### Scenario: LADO did not do its part
- **WHEN** the supervisor replies naming `w1` but no agent `w1` was started
- **THEN** the test fails

### Requirement: A live test blocked on one setup is a strict expected failure there

A live test that cannot pass on one setup of the live tests for a known defect SHALL be marked a strict expected failure on that setup only, its reason naming the defect, and SHALL run as any other test on every other setup; it MUST NOT be skipped for it, so that a cell or `make test-live-local` keeps its rule of a pass and no skip.

#### Scenario: Claude Code on the endpoint
- **WHEN** live.yml's claude cell runs on OpenRouter
- **THEN** the supervisor's spawn_worker and start_session tests run for
  Claude Code, and the cell passes only when they pass

#### Scenario: Claude Code on the subscription
- **WHEN** `make test-live-local` runs Claude Code on the subscription token, whose
  supervisor's `lado mcp` gets no login from Claude Code
- **THEN** those two tests run and count as expected failures, and Claude Code is green when
  the rest passed

#### Scenario: The defect is gone
- **WHEN** a test marked as an expected failure passes on its setup
- **THEN** the run is red, naming the test, so that the mark is removed

### Requirement: The integration and UI tests run in shards

CI SHALL run the integration tests per Python version (3.10, 3.13) in 6 jobs, each with
`-n0` and no Agent API dimension, and the UI tests in 4 jobs, each with `-n 2`, none of them running `make dist`. A
test SHALL be in exactly one shard of its layer, chosen by a stable hash
of its node id (`--shard K/N`), so a run never skips or repeats a test.

#### Scenario: Every test in one shard

- **WHEN** the integration tests are collected with `--shard 1/3`, `2/3` and `3/3`
- **THEN** each test is in exactly one of the three, and the same test lands in the same
  shard in every run

#### Scenario: No shard option

- **WHEN** pytest runs without `--shard`
- **THEN** it runs every collected test, as before

#### Scenario: The UI tests in four shards

- **WHEN** the UI tests are collected with `--shard 1/4` to `4/4`
- **THEN** each UI test is in exactly one of the four jobs `ui (1)` to `ui (4)`, and each
  of those jobs builds only the web UI's bundle before its tests

#### Scenario: No Agent API dimension
- **WHEN** CI runs on a pull request
- **THEN** no integration job has an Agent API dimension or sets an Agent API mode, and the jobs'
  names hold only the Python version and the shard

#### Scenario: Six shards per Python

- **WHEN** CI runs the integration tests on a pull request
- **THEN** each of the jobs `integration (<python>, 1)` to `integration (<python>, 6)` runs
  `--shard <k>/6` for both Pythons, and `ci-ok` fails when any of them fails

### Requirement: CI runs the boundary cell on every run

CI SHALL have a job `boundary`, one cell on GitHub's amd64 runner, that builds LADO's image from the run's code, prints `docker version`, and runs the boundary tests (marker `boundary`) against the image with the container cell's pass rule (pytest exits 0, a pass and no skip); it SHALL run on every CI run with no condition on the changed files, publish no image, and `ci-ok` SHALL need it.

#### Scenario: A new leak in a pull request
- **WHEN** a pull request makes a canary visible to the agent at the container place and
  no gap's entry names that finding
- **THEN** the job `boundary` fails, and `ci-ok` fails and names it

#### Scenario: Docker's version in the log
- **WHEN** the job `boundary` runs
- **THEN** its log shows the client's and the daemon's `docker version` before the tests

#### Scenario: The tests skip
- **WHEN** the boundary tests skip because no `docker` runs
- **THEN** the cell fails

#### Scenario: A pull request of the docs only
- **WHEN** every file a pull request changes is under `docs/`
- **THEN** the job `boundary` still runs

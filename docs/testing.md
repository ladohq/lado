# Testing

The test infrastructure (parallel runs, the lock, the fake agent, the live, smoke and
container tests, CI, the Windows probe) and the test layers. Moved from AGENTS.md's
Commands and Testing (LAD-82).

## Test infrastructure

Unit and integration tests run in parallel, one pytest-xdist worker per CPU; each test has
its own `LADO_HOME`, tmux server and repos, so tests must not share a fixed path, port or
file. To debug serially, with output in order: `make test PYTEST_ARGS=-n0` (`PYTEST_ARGS`
replaces `-n auto` and takes any pytest options, e.g. `PYTEST_ARGS="-n0 -k gate -x"`), or
`uv run pytest` without `-n`. Live tests always run serially.

`make check` runs the unit, integration and UI tests as three pytest runs, one after another
(`scripts/check_groups.py`): in one run xdist hands the integration tests, collected first,
to two workers while the others wait idle. Each group runs also after one that failed, a
group that collects no tests (pytest's exit 5) is no failure, `PYTEST_ARGS` applies to each,
and the last line names the groups that failed (`check: failed: integration, ui`).

One heavy test run per machine at a time: `make check`, `make test`, `make test-integration`
and `make test-ui` run under a lock (`scripts/check_lock.py`, an flock on
`/tmp/lado-check-<uid>.lock`, shared by every worktree, session and `LADO_HOME`). A second
run waits and prints once whose run it waits for (`check lock: waiting for the run in
<worktree> (pid N)`). The lock is the helper process's: it goes when the run ends, also on a
failure, Ctrl-C or a kill, and a process the run leaves behind does not hold it. The command
gets `LADO_CHECK_LOCK_HELD`, so `make check` takes it once for its parts.
`LADO_CHECK_LOCK=0` runs without the lock (a parallel run on purpose); CI calls pytest
directly and takes no lock. A plain `uv run pytest` takes none either.

Integration tests (`tests/integration/`) run a fake agent (`fake_agent.py`, provider "fake")
instead of a real agent CLI; it keeps its logs (`inputs.jsonl`, `seen.json`) in
`agent_helpers.fake_logs`, outside its config folder, so they outlive the agent. It talks to
`lado mcp` through its own small stdio JSON-RPC client, not the MCP SDK's (whose import
alone took a third of a second per launch). Like a real agent, it gets its task as a
message: in its first input, a line from `lado` with more to read makes it call
`read_messages` and run the bodies of LADO's messages as commands (later bodies it only
reads when told to). `FAKE_AGENT_CRASH_AT_START=1` in its environment makes it exit before
its first hook. A test keeps it busy with its `pause` command
and ends that pause itself (`agent_helpers.release`), never with a `sleep` it must act
within. The fake agent runs only what is typed into its window: a command that reaches it
mid-turn, in a LADO tool's result, is text to it and never runs. So a test sends a human
command that follows another turn, or reads "the last message" to an agent, once the agent
is settled (`agent_helpers.settled`: idle, and no message to it pending or sent), not just
idle: at a turn's end the hook queues the reminder of a human message answered in no chat
before it marks the agent idle, and that reminder starts one more turn (LAD-284). They use a temp `LADO_HOME` and their own tmux server
(`LADO_TMUX_SOCKET=lado-test-...`), and refuse to run otherwise. They run LADO's timers
short, `LADO_LOOP_INTERVAL=0.25` and `LADO_RETRY_DELAYS=2,0.5,0.5`, set for each test in
`tests/integration/conftest.py` (docs/design/agents.md; the first delay outlasts a prompt-submit
hook's confirmation under `-n auto`, the comment there says by how much); only tests set
either. Tests never use the default
`lado` tmux socket. `tests/conftest.py` clears `LADO_AGENT`, `LADO_SESSION`, `LADO_HOME`,
`LADO_TMUX_SOCKET`, `TMUX`, `LADO_CONTAINER`, `LADO_REPOS`, `LADO_ENV_DIR`, `LADO_LISTEN`
and `LADO_PUBLIC_HOST` for the test run, `LADO_AGENT_API_ADDRESS` and
`LADO_AGENT_API_QUEUE` (the integration tests give their own server's, below; a unit test
runs as in the server's own process, started long before, `tests/conftest.py`'s
`_server_taken_for_running`: its `lado start` takes the server for running and holds no
typed message for the server's start, as a real server would be started otherwise; a unit
test whose hooks or `lado mcp` must reach a server half takes `agent_api_here`, the Agent
API's entry listening in the test's process; `tests/test_agent_client.py` runs against a
fake server on a socket), and
`LADO_LAUNCH_VARS` with every name it lists
but `TMPDIR` (what the launch of the agent whose shell it is set, such as
`CLAUDE_CODE_TMPDIR`), so the tests run in an agent's shell (or LADO's image) as is,
and sets `LADO_AGENT_ENV=inherit`: agents get the test run's environment, not the user's
login shell (tests of the shell set their own `SHELL`). Its autouse `agents_tmp` gives each
test its own `TMPDIR` and `LADO_TEMP_PARENT` (outside `tmp_path`): the agents' temporary
folders (docs/design/agents.md) go there, also an agent's whose environment has no `TMPDIR`
(a worker an agent's `lado mcp` spawns), never into the real `/tmp`. It also sets
`LADO_NO_UPDATE_CHECK=1`, so no test looks on PyPI; the tests of the update check switch it
on with the `published` fixture, a local index (`LADO_UPDATE_INDEX`). And `LADO_GUIDE=0`, so
no UI starts the first-run guide by itself and no server makes its record; the guide's server
tests (`tests/test_server_guide.py`) and its UI e2e test remove it. Likewise
`LADO_TELEMETRY=0` (and no `DO_NOT_TRACK` or `LADO_TELEMETRY_URL`), so no test sends
statistics: `telemetry_on` switches sending on towards a closed local port and stores the
yes, `telemetry_endpoint` adds a local endpoint that keeps each request. An autouse guard
(`_no_statistics`) fails a test when sending is not off by `LADO_TELEMETRY=0` before it, or
when, after a test without `telemetry_on`, its `LADO_HOME` holds `telemetry/sent.json` or a
file in `telemetry/outbox/`; the live and smoke tests, under `tests/`, get it too. And
`BROWSER=true`, so no test opens a browser (`lado bug-report`'s `y`: `webbrowser` runs
`true <url>`), a test that forgot to replace `webbrowser.open` neither
(`tests/test_cli_bug_report.py` checks it is set). No test sees the GitHub login of the
machine running it (`lado doctor`, the agents): conftest drops GitHub's token and host
variables and points `GH_CONFIG_DIR` at an empty folder of the run, and the autouse
`_no_gh_login` makes doctor's `_gh_token` find none in a unit test; the tests of a login give
their own, with a stub `gh` on PATH.

No test leaves a process alive (`tests/leftovers.py`). Every process a test starts carries
the test's `LADO_HOME` in its environment: the tmux server, the agents, their hooks and
`lado mcp`, the session loop, `lado server`, a real CLI and its children. After killing the
test's tmux server, the `isolated` fixtures of the integration, UI, smoke and live tests
wait up to 10 s for those processes to end (no longer than they take), then kill the rest
and fail the test, naming each by pid and command. Before that the integration tests check
that each session loop ended by itself within the same 10 s ("session loops still running
10s after the test"); one pass of a loop can take seconds on a loaded runner, and no test is
retried. The UI `server` fixture kills its `lado server` itself when it does not stop.
Each pytest process (each xdist worker too) also sets `LADO_TEST_PID` to its own pid, which
every process it starts inherits: a run's start kills the processes whose `LADO_TEST_PID`
names a pid no longer alive (a run killed from outside, a crashed worker), from any worktree
of the machine, and removes the `lado-test-*` tmux sockets no server answers on; a living
run's processes are never touched. At its end, each pytest process kills what still carries
its own mark and fails the run under "processes left by the test run, killed"; an xdist
controller checks after xdist has stopped its workers, which carry its mark from their start
(the environment a process was started with is what is read), and each worker hands it what
it left. From the start of a test's setup to the end of its teardown, the pytest process
also sets `LADO_TEST_ID` to the test's node id, so the report names each process with the
test it was started in (`<pid> <command>, started in <node id>`); a process started outside
a test is named by pid and command alone. The environment is read from `/proc` on Linux and
with `ps -E` on macOS. `LADO_TEST_PID` and `LADO_TEST_ID` are marks of the test suite only:
LADO itself neither sets nor reads them.

In the integration tests the `isolated` fixture of `tests/integration/conftest.py` sets
`LADO_AGENT_API_ADDRESS` (`agent_socket.socket_path` of the test's home) for each test and
the processes it starts, and starts a `lado server` of its own on the test's `LADO_HOME`
(`fake_provider.py server --port 0`, so it knows the fake providers) once the test's
environment is set, with `LADO_REPOS` the test's workspace (never the user's `~/workspace`),
its output in a folder outside `tmp_path`, shown when it does not come up. The fixture stops
it after killing the test's tmux server and before the session-loop and leftover checks, so
a server that outlives its test is a leftover that fails it. Each test has its own home,
socket and port, so parallel workers share none; the start and stop cost about 0.8 s a
test. The server sees the environment as it was at the test's start (with LADO's own retry
delays when the test takes `production_retry_delays`): a test that needs a
server for its API takes `lado_server` (the fixture's server, or one started the same way
when none runs). A test of the server process itself (its start, stop, a second start,
`lado ui`), or whose server must see a setting the test makes first, is marked
`own_server`: the fixture starts none for it, the address is still set, and the test starts its
own (with `fake_provider.LADO` when fake agents reach it), or `lado start` brings one up;
`server_on_path` starts it with a PATH of the test's.
An agent's hook or `lado mcp` that finds no server starts one
(lado.server_start), so a test that needs the server down while agents run takes
`server_down`, a function that stops it and holds its lock until `server_again` or the
test's end; a test of the start on demand stops it with `server_run.stop()` and holds
nothing. The starter's command in the test's process and in the fake provider's `lado` is
`fake_provider.server_command` (the fake providers known, `--port 0`). The teardown kills the
test's agents, then holds the lock while their last hooks end and the leftovers are
checked: any server of the test's home, one started on demand included, has ended by then.
A unit test never starts a real server: `tests/conftest.py` makes the starter's command
fail at once, so one that reaches it unpatched fails loudly. A hook or `lado mcp` a test runs by hand carries the agent's token, as a launch
gives it: the server refuses a call without one. A test of an agent an older LADO launched
in its own process (`test_older_launch.py`) runs its hooks and `lado mcp` without the
address, with the old variable's name and value from `agent_helpers.OLD_MODE_VARIABLE` and
`OLD_MODE`, spelled there in parts so that the check for leftover words finds them only in
LADO's history. Locally: `make test-integration`, or `uv run pytest -m integration <files>`.

Live tests (`tests/live/`) run the real CLIs with the same isolation, every provider on one
remote endpoint, set up by its entry in `live_models.SETUPS` (Claude Code may instead run on a
subscription token, below), with nobody's login:
`LADO_LIVE_ENDPOINT` (its base URL, ending in `/v1`; no default), `LADO_LIVE_API_KEY` (its key,
only ever in the environment) and `LADO_LIVE_MODEL` (the model, with tools and, for the image
test, vision), each CLI's own `LADO_LIVE_<CLI>_MODEL` winning (for OpenCode and Kilo with the
prefix `endpoint/`, as `LADO_LIVE_KILO_MODEL=endpoint/<model>`: without it the CLI goes past the
endpoint). A test skips, naming what to
set, when any of them is unset or its CLI is missing, so a run of skips proves nothing: `make
test-live` without them ends with no failure. E.g. `LADO_LIVE_ENDPOINT=https://openrouter.ai/api/v1
LADO_LIVE_API_KEY=<key> LADO_LIVE_MODEL=<model> LADO_LIVE_IMAGE=1 make test-live PROVIDER=codex`.
The live tests run with the server `lado start` brings up; one case starts its own
`lado server` first (`server_mode` in `tests/real_clis.py`, shared with the smoke tests): a
real CLI's calls of the simple tools made by the server. At its teardown it stops the server and holds its lock until `isolated` has
swept the test's processes, so a dying agent's late hook starts no server meanwhile.
A local server can serve as the endpoint, when it has the APIs below. The models CI uses are
in `live.yml`'s matrix, one per provider. A cell's model must be served on OpenRouter by more
than one host (`https://openrouter.ai/api/v1/models/<model>/endpoints`), as one host's
exhausted quota fails every run with a 429 (`qwen/qwen3.7-flash` in 0.46.1rc1), and declare
tools and images; among those, one whose tool calls held in a trial of three runs per CLI and
one of the cells at once, then the cheapest (a cheaper model that answers a tool call wrongly
makes a cell red at random, as `openai/gpt-5-nano` did). Codex needs no OpenAI model there.
The trial that chose them: `docs/superpowers/reports/2026-11-11-live-model-several-hosts-trial.md`
(the earlier one, `2026-11-07-cloud-live-tests-trial.md`, is history).
A paid model only with a limited key and the human's yes; the schedule in CI is that yes,
given once by LAD-231.

What a real CLI sees is its test's to say. Before its setup, each smoke and live test removes
from its environment every variable whose name marks a credential or a CLI's own setting
(`real_clis.is_credential`: a name holding `KEY`, `TOKEN`, `SECRET`, `PASSWORD`,
`CREDENTIAL` or `AUTH`, one starting with `ANTHROPIC_`, `CLAUDE`, `OPENAI_`, `OPENROUTER_`,
`CODEX_`, `OPENCODE` or `KILO`, and git's config of the environment, `GIT_CONFIG_COUNT` with its
keys and values), but the test's own `CLAUDE_CONFIG_DIR` and `CODEX_HOME` and LADO's own
`LADO_*` names, which no CLI reads and LADO gives its agents. Then it sets only the variables
its provider's setup names, the credential among them. A list of names to remove lagged
behind the providers each CLI reads: Kilo and OpenCode took an `OPENROUTER_API_KEY` of the
shell for a login, as in LADO's container. The rule also takes an outer agent's `CLAUDE_CODE_*`
variables away when the tests run from an agent's shell.

Each provider has one source of the model, in the environment every LADO process of the test
inherits. OpenCode and Kilo reach the endpoint as a chat completions API, by a config file of
the test as `OPENCODE_CONFIG` / `KILO_CONFIG` (the `endpoint` provider and `model`, the key as
`{env:LADO_LIVE_API_KEY}`). Every live CLI gets a home of the test's own (`HOME` and its
`XDG_*` folders, `real_clis.own_home`, as the smoke's), so none reads a login or config of the
machine (Kilo keeps its login in its data folder) or writes its logs and databases there; Kilo's
and OpenCode's TUI takes the model an agent used last over the config's, and the model each
recorded in the test's state is checked after the run. OpenCode's config folder in that home
gets `@opencode-ai/plugin` ahead from the smoke's fixture `opencode_plugin_package` (now in
`real_clis`, a failed npm install fails the test with npm's output): OpenCode's own install at
its first start takes about a minute, past the test's 60 s wait for an idle supervisor
(LAD-346). Codex reaches it as a Responses API, by the test's own user Codex config, which LADO
carries (`model`, `model_provider = "endpoint"`, the key by its `env_key`); the endpoint must
keep the MCP tools Codex sends. Claude Code reaches it as an Anthropic API:
`ANTHROPIC_BASE_URL` is the endpoint without its `/v1`, the key goes as `ANTHROPIC_AUTH_TOKEN`
(a token it takes without asking; a new `ANTHROPIC_API_KEY` is a question) and the model as
`ANTHROPIC_MODEL` and `ANTHROPIC_DEFAULT_HAIKU_MODEL`, as its background calls name a haiku of
their own; each answer in its transcripts is checked to be on that model. The key is a value
there, as Claude Code has no reference to a variable. A failed test's evidence has the key and
the token redacted. After each live test, before its home is removed, `no_secret_left`
(`tests/live/conftest.py`) fails, naming the files, when any file of LADO's home (the agents'
config folders, `lado.db`, the logs), the test's Claude config, Codex home or folder (its repos
and its CLIs' home with their logs and databases) holds the key or the token; `env.json`, an agent's environment for its window, is removed once read.
The image test skips before it
sends an image unless `LADO_LIVE_IMAGE=1` (unset or another value: the model takes none), and
fails when a model that declares it does not see the image.

Claude Code's live tests may run on a subscription instead of the endpoint: with
`LADO_LIVE_CLAUDE_OAUTH_TOKEN` (a long-lived token of `claude setup-token`) and
`LADO_LIVE_CLAUDE_MODEL` set and no `LADO_LIVE_ENDPOINT`, the CLI gets the token as
`CLAUDE_CODE_OAUTH_TOKEN` and the model as `ANTHROPIC_MODEL` and
`ANTHROPIC_DEFAULT_HAIKU_MODEL`, with no base URL: Anthropic's own API. Both an endpoint and a
token make the tests skip, saying to set one. Only that variable of the tests turns it on: a
`CLAUDE_CODE_OAUTH_TOKEN` or a login found on the machine never does, so `make test-live` does
not quietly spend a developer's subscription. On it, an answer names the model's dated id
(`claude-haiku-5-5-20261015`), which the model check takes for the test's. Unit tests cover
the login check's logic and `CLAUDE_CODE_OAUTH_TOKEN`, the smoke trust, onboarding and the
start without a dialog on Linux and macOS. Still not proved end to end, and left to the
human's daily use of LADO: the keychain and the macOS graphical session (`gui_session.py`), a
real token's refresh, and a human's own `.claude.json`. On the subscription the supervisor's
spawn_worker and start_session tests are strict expected failures: Claude
Code removes `CLAUDE_CODE_OAUTH_TOKEN` from its MCP servers' environment, so the supervisor's
`lado mcp` has no login to give the Claude agent the server starts (BACKLOG). They still run,
count as `xfailed`, not skipped, and a pass fails the run, saying the mark can go; on an
endpoint they run as for any CLI.

A live test checks LADO's state exactly (the agents, windows, worktrees, branches, messages
and processes it made or removed) and a model's reply only for the fact it asked the model to
carry (a name as a word, or a word's start, case aside), waited for among all that model's
replies to the recipient (`reply_with` in `tests/live/test_live.py`), never as one exact
first reply: a model may act on a message's notification line before it reads the message,
and say so first.

### A live run here before a merge

`make test-live-local` (`scripts/live_run.py`; `PROVIDER=claude`, or several: `uv run python
scripts/live_run.py codex kilo`) runs the live tests of each CLI one after another, as a cell of
`live.yml` does, from the working copy, without `tests/live/test_codex_login.py`:

- Claude Code on the human's subscription: the token in
  `~/.config/lado-live/claude-oauth-token`, on `claude-haiku-5-5`, the cheapest Claude model
  the tests hold on, as the session's own agents share the subscription's limit;
- Codex, Kilo and OpenCode on OpenRouter with `$OPENROUTER_API_KEY`, each on its model of
  `live.yml`'s matrix.

Each CLI's pytest gets the shell's environment without `OPENROUTER_API_KEY`,
`CLAUDE_CODE_OAUTH_TOKEN` or any `LADO_LIVE_*`: the key goes as `LADO_LIVE_API_KEY`, the token as
`LADO_LIVE_CLAUDE_OAUTH_TOKEN`, with a `TMPDIR` of the run's own in a folder only its owner can
read. Its output goes to a log there, never to the terminal; both secrets are redacted in the
logs and the evidence, also where a window tore them, before anything is printed or kept. The
terminal shows one line per CLI as it starts and ends, then the report: per CLI its result
(`passed N`, or `red:` with pytest's summary or the reason), time and cost, the totals, the
key's limit left and each CLI whose `--version` is not its pin in `scripts/smoke_ci.py`. The
report, the logs and the evidence stay in the folder its last line names (`--out DIR` picks
it). A CLI is green only when its tests passed and none skipped; no token file, one others can
read, or no key makes it red at once, and the others still run. Exit 0 only with every CLI
green.

The cost of a CLI on OpenRouter is the key's usage (`GET https://openrouter.ai/api/v1/key`)
after its tests, read until two reads agree, minus before. Anything else the key spent
meanwhile, another agent's run on the same key, is in it. A usage that cannot be read makes the
cost `unknown`, never the run red. Claude Code's cost is `subscription`.

The token, made once by the human, valid for a year. From the folder that holds LADO's
`compose.yaml`:

```
docker compose exec -it lado claude setup-token
#   opens a sign-in link; when it is done it prints a token (sk-ant-oat01-…): copy it
docker compose exec -it lado sh -c 'umask 077; mkdir -p ~/.config/lado-live; cat > ~/.config/lado-live/claude-oauth-token'
#   paste the token, press Enter, then Ctrl-D
docker compose exec lado ls -l .config/lado-live
#   expected: -rw------- … claude-oauth-token
```

LADO without Docker: the same commands without `docker compose exec -it lado`. The command
refuses a token file whose mode gives any right to the group or others, naming `chmod 600`. To
revoke the token, sign out of it in the Claude account and delete the file.

When: before merging a change of LADO's talk with the CLIs (`src/lado/providers/`, `hooks.py`,
`mcp_server.py`, `mcp_stdio.py`, `agent_env.py`, `runtime.py`) or of `tests/live/`, run
`make test-live-local` on the pull request's head in LADO's container, all four CLIs, and put
the report's table in the pull request. A red run blocks the merge until its cause is known;
a provider's outage is rerun once. Claude Code's subscription runs once per such change. Runs
while debugging count toward the work's budget on OpenRouter too. `make test-live` stays the
generic target, on whatever endpoint the shell names.

The passive supervisor of the live kit is
read-only (no command tools; LADO's run messages to it name the human's ways; its role lets
it answer the human with `send_message` and use no other tool), and every
live test fails when a `repo_changed` event names it; the test merges only while it is idle.
No Codex agent asks whether to trust the test's repo: LADO's config of each agent trusts
it, and the test fails if Codex asks. `tests/live/test_codex_login.py` runs a Codex session
with a worker on OpenAI's model and a real ChatGPT login, shared by the agents' links, each
agent started on the file made stale so it refreshes it (a running Codex keeps its login in
memory and reads the file again only when its own tokens need a refresh): only with `LADO_LIVE_CODEX_HOME` naming a Codex home the human
logged in to (`CODEX_HOME=<dir> codex login --device-auth`), else it skips.
Unit tests get a `CODEX_HOME` of their own (`codex_home`, `tests/conftest.py`), never the
user's `~/.codex`, and an `XDG_STATE_HOME` of their own (`user_state`), never the user's
`~/.local/state`, where an OpenCode or Kilo agent's /model memory starts from. If Claude Code's workspace trust dialog shows in a live test, the test
fails with LADO's reason. Every test gets a Claude config of its
own (`claude_config` in `tests/conftest.py`, autouse, `CLAUDE_CONFIG_DIR` outside
`tmp_path`), which trusts the `repo` fixture's folder, never the user's: LADO writes the
trust there; `trust()` with no folder lets a test see the write, `refuse()` the fallback
question.

Smoke tests (`tests/smoke/`, marker `smoke`) run each provider's real CLI with the live
tests' isolation and helpers (`tests/real_clis.py`, shared by both) but no model: each CLI
gets a home of its own (`HOME`, `XDG_*`, `CLAUDE_CONFIG_DIR`, `CODEX_HOME` in the test's
folder; never the user's config, skills or keys) whose config points it at `fake_endpoint`,
a server on `127.0.0.1` that answers every request with 401 (Anthropic's or OpenAI's error
body) and keeps each request. Claude Code: `ANTHROPIC_BASE_URL`, a fake
`ANTHROPIC_AUTH_TOKEN` (an `ANTHROPIC_API_KEY` it has not seen is a question),
`CLAUDE_CODE_MAX_RETRIES=0` (it retries every 401 ten times), and a `.claude.json` that has
the onboarding and the bypass permissions disclaimer done but not the repo's trust, which
LADO records (the test checks the entry and the start's line); Codex: a
`model_provider` at the endpoint (`wire_api = "responses"`, a fake `env_key`); OpenCode and
Kilo: a global config with an OpenAI-compatible provider at it, the model given as
`--model`. The fixture `smoke_provider` gives a CLI's list of models 60 s
(`base.MODEL_LIST_TIMEOUT`), not the users' 15 s: in a fresh home `kilo models` fetches its
list from the network, on a runner shared by three workers (LAD-295); a list that never
answers still fails the test with LADO's warning. It gives a CLI's login status command 60 s
too (`base.LOGIN_TIMEOUT`), not the users' 10 s: `kilo auth list` reaches the network on
every call, on a runner shared by three workers (LAD-317); a status command that never
answers still fails the test with `unknown`. It gives OpenCode's config folder
`@opencode-ai/plugin` of the installed OpenCode's version ahead (`package.json`,
`package-lock.json`, `node_modules`), made by plain npm once per pytest worker (the fixture
`opencode_plugin_package` of `real_clis`, which the live tests share, its npm cache in the worker's temp folder; a failed install fails
the test with npm's output): at every first start in a fresh home OpenCode 1.18.35 installs
it itself for about a minute, three tests at once on a runner, past LADO's 45 s of no sign
(LAD-343). No test meets that first start any more: task LAD-347 holds what a user sees
there. One test, per installed provider (a missing CLI skips): the session starts and
the supervisor's session-start hook makes it idle, its CLI lists LADO's MCP tools
(`mcp_ready`), the human's message with a body is delivered by its own hook, its turn ends
on the endpoint's error (`turn_error`), a worker's task is delivered, and `lado stop` leaves
no process. Codex CLI starts its session only on its first input and runs no hook for a
turn that ends on an API error (on a model server LADO reads it from the journal, as
the Responses tests below show): its smoke checks that `runtime.FIRST_INPUT` is
delivered instead of the human's message and the turn error, in code, never a skip. A
failed smoke keeps its evidence as a failed live test does. `make test-smoke
[PROVIDER=...]`; not in `make check`, which has no CLI. The 401 endpoint is
`tests/fake_endpoint.py` (standard library only), also a script, `python fake_endpoint.py
<port> <log file>`, for the container tests. It keeps the names of the tools each request
offers the model (`Endpoint.tools`, and `tools` in the log's line; a namespace's as
`<namespace>.<name>`), so a Codex test checks that an agent on a model whose metadata
brings Codex's own subagents (gpt-6-sol) gets none of them, after a control: a plain
`codex exec` on the same home gets `collaboration.wait_agent`, or the test fails saying the
model no longer brings them. It keeps the model each request asks for too (`Endpoint.models`):
per provider, a session started with a model (`lado start --model`; OpenCode and Kilo
without the test's `--model`, as the CLI itself) asks the endpoint for that model. Its
`Anthropic` and `Responses` servers and `fake_model_server.Server` take a `refusal` once a session
is up: every model request then gets that status and body, with `Retry-After: 1` so that a real
CLI's repeats of a 429 take seconds; the smoke counts the requests per CLI on a 401 and a 429, the
key echoed. `Responses` is the same scripted turn for Codex CLI, in its tools' `namespace`, with
the usage it is told to report. Its tests are the only layer that catches a Codex update that
changes what LADO reads: the journal's format, the catalogue's (real `/model` shows the agent's
one model), the tools of a request, a compaction past LADO's limit.

The three scripted servers, `Anthropic` (Claude Code), `Responses` (Codex) and
`ChatCompletions` (OpenAI's chat completions, streamed, as Kilo and OpenCode speak it through
`@ai-sdk/openai-compatible`), share one script: a message with `RUN_TOOLS` runs the CLI's
shell (it touches the test's marker), then LADO's `list_agents`, then LADO's `send_message`
to the human with the summary `WROTE`, then ends the turn on text; `Anthropic` and
`ChatCompletions` start at `list_agents` on `RUN_MCP`, while Codex's turn always starts at the
shell, as no test sends it `RUN_MCP`; a request with no tools (OpenCode's title) gets text. A LADO tool is asked for
only when the request offers it (Claude `mcp__lado__<tool>`, Codex the namespace that holds
it, Kilo and OpenCode the function `<server>_<tool>`), else the turn ends on text and the
test's wait fails; each keeps every tool result's text and error flag (`tool_result`). What
the smoke proves of each CLI's two paths to LADO: its hooks (or plugin) reach LADO, as the
session start (Codex: its first input), each message's delivery and each turn's end are
recorded only by them and waited for; its LADO tools run through `lado mcp`, as
`check_lado_tools` (`tests/smoke/test_smoke.py`) reads `list_agents`' answer, no error and
naming the supervisor with its `status_since`, and finds the supervisor's message to the
human in LADO's database. Claude Code's tool turns (`turn_with_tools`, and auto mode's with
`RUN_MCP`) and Codex's run on a saved server of their API; Kilo's and OpenCode's in
`test_a_cli_on_a_server_calls_lado_s_tools`, on a saved chat completions server with its
key.

`tests/smoke/test_hook_waits.py` holds the facts of the table "Hook events by CLI" in
docs/design/agents.md: what each CLI does when LADO's hook or plugin handler runs long. Its
fixture `slow_hooks` makes every hook command LADO writes (`base.hook_argv`) run through
`tests/smoke/slow_hook.py`, which marks its start and end with the time and its pid in a log,
sleeps for the events a test names, then runs LADO's hook; a test gives Claude Code
(`claude._timeout`) or Codex (`codex.HOOK_TIMEOUTS`) a limit of 3 s for its event, watches
the hook's pid end, and times the CLI's next step: its request at the endpoint (`Responses`
keeps when each request came, `result_at`), its next hook, its dialog in the window, its
exit. Per fact and CLI one test, each about 20 s at most: Claude Code's and Codex's hooks
past their limit (killed at it, and whether the turn waited), Claude Code's `Elicitation`
through `tests/smoke/form_mcp.py` (an MCP server whose tool asks for a form, in the
repository's `.mcp.json`; `Anthropic` calls it on `ASK_FORM`), Codex's `PermissionRequest`
and `Interrupt` in mode `default` (`Responses.escalate` has the shell ask to leave the
sandbox), and Kilo's and OpenCode's waits for `chat.message` and `session.idle` and their
`dispose` at `/exit` and at `tmux kill-server`. Each assertion was seen red first: with no
sleep, and for the two waits of Kilo and OpenCode with a handler that returns at once and a
prompt typed late. After a test the fixture kills the tmux server, then every wrapped hook of
its log, found by its command line, not by its marks: a hook that started as the CLI ended
may have no start mark yet, and outlives the CLI (Codex's `PostToolUse` after
`send_message`, LAD-352).

The two `dispose` tests of Kilo and OpenCode record each step of the agent's end (LAD-382):
the fixture `traced_plugin` writes a wrapper module into the test's folder that imports
LADO's plugin by its file URL and marks, synchronously, its own init and the `dispose` call
and return in a log, and points `OpenCodeFamily.plugin` at it; `EndWatch` takes the pane's
process and its descendants once the agent is idle and polls them, the marks, the hook's
marks and LADO's `ended` record every 50 ms. Each test still fails when its awaited step
(LADO's record at `/exit`, the hook's start at the kill) has not come within `DISPOSE_WAIT`,
but first watches up to `LATE_WAIT` (20 s) more, and its message names the first step that
never came after the last that did ("the CLI still runs", with whether `/exit` is still
unsent in the window; "dispose was never called"; "its hook never started"; "LADO was not
told") or "slow: ... X s after the end". Each verdict was seen once with a probe (a
temporary edit). At `/exit` a command still seen unsent 3 s after its Enter gets one more,
printed and recorded as `second_enter`. Every run records the timings as the test's
property `dispose_timings` (one JSON object, seconds after the end), which reaches the JUnit
report `scripts/smoke_ci.py run` writes into the cell's uploaded folder
(`smoke-<provider>.xml`).

The model servers of `lado model-server probe`'s tests are `tests/fake_model_server.py`
(standard library only): a `Server` on `127.0.0.1` with a profile (`openai`, `ollama`,
`lmstudio`, `anthropic`, a gateway that answers 400 to every path, a provider's list, a redirect,
one that hangs, one that holds a POST by `Held`, …), optionally behind a key and under a gateway's path, that keeps each request with
its headers and body; also a script, `python fake_model_server.py <profile> <port file>
[<key>]`, for the integration test that runs the real command against it. A held POST is
tested under the fixture `short_ceilings` (`tests/conftest.py`): 1.5 s for both of the probe's
ceilings instead of the users' 5 s and 15 s, as a request that must answer missed 0.3 s on
loaded CI runners (LAD-337).

Container tests (`tests/container/`, marker `container`) run LADO's image (`docker/`) with
real Docker and no model, driving the `docker` CLI from the host against an image built
already (`make docker`; `LADO_TEST_IMAGE`, else `lado:local`); they skip when Docker does
not run or the image is missing. Each container, volume and compose project a test makes is
named with the test run's own prefix, `lado-test-<run hex>-<hex>` (`container_helpers`), so
a run beside it is never taken for one left behind; it runs with `LADO_TELEMETRY=0` and
`LADO_NO_UPDATE_CHECK=1` and is removed after the test by a finalizer, also on a failure.
A run that gets SIGTERM (a tool's timeout) or SIGHUP (a closed terminal) ends as on Ctrl-C,
through the finalizers. While it lives a run holds an flock of `<prefix>lock` in
`/tmp/lado-container-runs-<uid>/` (`LADO_CONTAINER_RUNS` overrides it), outside every
checkout and `$TMPDIR`, so each worktree's run sees the others' (`container_runs.py`); the
run that frees the last lock removes the empty folder, and a run making its lock while the
folder goes makes it again. At
its start it removes the containers, volumes, networks and image tags of each prefix whose
lock is free (a run killed with SIGKILL, or by a second Ctrl-C in its teardown), then the
lock file, and touches no prefix whose lock is held; `lado-test-*` objects of a prefix with
no lock file (a run before the lock, another machine on the same Docker) and any removal
that failed are named in one warning with the command that removes them, never removed.
The session's teardown fails when a container, volume, network or image tag of the run's
prefix is left, naming it, and keeps the lock file for the next run to reap; else it
deletes it. `test_cleanup.py` stops a run of `cleanup_target.py` (a name pytest does not
collect by itself) from outside: after SIGTERM nothing of its prefix is left, after SIGKILL
the reaping removes it all. They
check: one `docker run` serves `/api/health` (the wheel's version) and the UI on its
`LADO_PORT` (8765 without it), with the container note in `docker logs` and `lado ui
--no-open`'s link on that port; `lado doctor` has no `[FAIL]`, says `in a container` and
each of the four agent CLIs `ok`; Node 26 and `npx` in a login shell; a Claude Code
session against the fake endpoint, run inside the container on its own loopback and given
through `~/.profile`, gets its supervisor to idle, the window's process is the `claude`
binary itself (`/proc/<pid>/exe`), and `lado doctor` run with exactly that process's
environment (`/proc/<pid>/environ`) says `in a container`; `docker/compose.yaml` serves on
its `LADO_PORT`, its `lado doctor` names the workspace at the host's path as `LADO_REPOS`,
its `config` takes the workspace from `LADO_WORKSPACE`, else from `LADO_PROJECTS`
(`LADO_WORKSPACE` winning), its `up` refuses without either, naming `LADO_WORKSPACE` and
making no folder on the host, a LADO project made in it is on the host and not outside the
workspace for the UI's folder check, its `config` refuses without `LADO_VERSION` (naming
it), and it runs `ghcr.io/ladohq/lado:<LADO_VERSION>` with it and `LADO_IMAGE` when that is set.
Two LADOs (`test_two_lados.py`): two compose projects, each a folder of its own with a copy
of compose.yaml and its own `.env` (`COMPOSE_PROJECT_NAME`, `LADO_PORT`, `LADO_IMAGE` a tag
of the run's prefix, `LADO_WORKSPACE`), no `-f` or `-p`; a new image reference in the first's
`.env` and its `up -d` leave the second's container id, start time and image as they were;
`docker compose down` of the first leaves the second's session running, its supervisor the
same process, and its `lado.db` with no session stopped; the update's two have each a
`secrets/` of its own (`LADO_SECRETS=./secrets`), the stop's two none. Such a folder is
conftest's `folder(name, **settings)`, the `compose` fixture a project with no
`LADO_SECRETS`.
The installer (`test_install.py`): `docker/install.sh --yes --no-open` with the working
copy's `compose.yaml` (`--source`), the image under test (`--image`) and a folder of the
run's prefix (`--dir`, conftest's `installed`, so its project `lado-<folder>` is the run's),
a home of its own and Docker's own config; its printed link answers 200, a rerun of the
same version changes no file and keeps the token, an `.env` set to `0.0.1` is updated with
`compose.yaml.bak` and the user's line kept, and `--phone` prints the other device's link.
Every other behaviour of the installer is a unit test: `tests/test_install_sh.py` runs it
under dash and bash on a faked host (`tests/install_fakes.py`: a PATH of its own with
links to the base tools and fake `docker`, `curl`, `git`, `uname` and friends that log
their argv and `LADO_*`/`COMPOSE_*` and answer from per-test settings; `sleep` returns at
once), its questions through a pty driven by a process of its own (forking a
multi-threaded pytest worker may deadlock); `tests/test_install_ps1.py` reads
`install.ps1` and, with `pwsh` on PATH (GitHub's Ubuntu runners), parses it and runs it:
under `Invoke-Expression` it leaves the caller's `$ErrorActionPreference`, strict mode and
functions as they were, its script-block form takes the switches, a file run exits with its
code, and with fake `docker` and `wsl.exe` on PATH it runs its version's `install.sh` in
Ubuntu (never `docker-desktop`) with the switches' flags. Its behaviour on a real Windows
is checked by hand (docs/release.md).
The secrets folder (`test_secrets.py`; only fake values): compose with no `LADO_SECRETS`
and no folder starts, `lado doctor` exits 0 with `[info] … /run/secrets: none` and the hint
naming `LADO_SECRETS=./secrets`, a Claude Code session reaches idle, and `docker compose
logs` names neither `/run/secrets` nor `LADO_ENV_DIR`; `LADO_SECRETS=./secrets` and a
fake `YOUGILE_API_KEY` in `secrets/` reach the supervisor's process and doctor's `[ok  ]`
line;
with the line but no folder `up -d` fails naming the path and makes no folder.
The sessions (`test_sessions.py`): `docker compose stop` with a Claude Code session and one
stopped by hand exits 0 with the stop's line naming only the first, both stopped in
`lado.db` and only the first marked; `start` (and `down`, then `up -d`) resumes it with the
resumed line and its supervisor idle, the other stays stopped, and `lado doctor` warns about
no agent config folder; `docker kill`, then `docker start`, resumes it too; three sessions
stop within Docker's default ten seconds with exit 0, all marked; a new image on a home
volume with a session not stopped (`old_home(running=True)`) prints the upgrade line before
the resumed line.
The workspace (`test_projects.py`): with the test's
folder mounted at its own path, a worker spawned in the container commits in its worktree,
and on the host `git status` works there, `git worktree list` has no `prunable`, the file
and the commit's object belong to the host's user (uid 1001 on GitHub's runner), and the
worker's process has the container's `LADO_REPOS`; a projects volume owned by 2001
(`projects_volume`) makes `lado` uid 2001, its home too, leaves no sudo rule, `docker exec
lado ui` works, and a restart (under 8 s) keeps the uid; the same home volume in a new
container with a workspace of 2002 is 2002's, with `lado doctor` clean and `lado ls` working;
an owner of 0 keeps 1000 and warns in `docker logs`, as does a `LADO_REPOS` not mounted; a
gid of 0 is not taken; with the entrypoint replaced (the sudo rule left), a `setpriv`
first on the PATH its caller hands over does not run as root; with no-new-privileges,
`--cap-drop ALL` or `--read-only` the server starts as uid 1000 and `docker logs` says why.
The agents' access (`test_access.py`; only fake values): a secrets folder of the host at
`/run/secrets` gives a kit role's MCP server its `${TEST_KIT_KEY}` and the supervisor the
variable, `lado doctor` names it, and neither `docker inspect` nor `docker logs` holds the
value; `LADO_GIT_NAME` with an apostrophe and `LADO_GIT_EMAIL` are a commit's author and
committer, a new email on the same home volume replaces the old, and without them
`docker logs` warns; a `GH_TOKEN` of the folder and a `gh` login on the home volume give
github.com no password (`git credential fill`) and the real `gh` no token, until github.com
is a saved git server, whose token both then take; and compose started with an old `.env`'s
`LADO_SSH_AGENT` naming a socket of the host has no `/run/lado`, ssh host keys or ssh sudo
rule, no `SSH_AUTH_SOCK` in a login shell or the server, no word of ssh in its logs or
`lado doctor`, and `sudo -n -l` grants nothing.
A new image on an old home volume (`test_migration.py`; `old_home` seeds a volume with a
`lado.db` this checkout's `lado.state` made on the host, a stopped session in it, at the
schema before by `previous_schema`): the server migrates it, `/api/health` answers,
`backups/lado.db.schema-<N>` is there, `docker logs` has the upgrade line and `lado ls`
lists the session; a lado.db whose last step fails (its column there already) exits the
container with the message (the way back: the image of the version before) and no
traceback in `docker logs`, its schema kept; compose's header steps back, run as written
with the version before as `LADO_IMAGE` (a tag of the run's prefix on the image under
test), put the backup's schema back and start that image.
The browser (`test_browser.py`): on a new home volume the Playwright of `uv.lock` (`uv
tool run --from playwright==<version>`) installs its headless shell, whose `ldd` names no
library `not found` (the missing ones in the failure), and launches Chromium, which renders
a page with Latin and Cyrillic text and gives it back, its screenshot in `<temp
dir>/lado-container-shots/` (in CI's artifact `container-<arch>-<k>` of its shard); a new home volume has no
`~/.cache/ms-playwright` and no `chromium`, `chromium-browser` or `google-chrome` on
`PATH`. So the UI tests run in LADO's image after `make browser`. The
toolchains' Go test (`test_toolchains.py`) has mise install Go from a mirror inside the
container (`python3 -m http.server` on its loopback), fed by one download of the archive on
the host per run, checked against its sha256; each install is bounded by `timeout` and its
failure shows both exit codes and mise's debug logs (LAD-178). glab (`test_glab.py`): a login
shell's `glab --version` is the Dockerfile's `GLAB_VERSION`, its layer (`docker history`) at
most 60 MB; a GitLab user API run inside the container over https under a test authority,
saved with LADO's own Python as a GitLab with that authority, and the agent's configuration
written by `git_servers.glab_variables`: `glab auth status` is logged in, `glab api user`
carries the token, another host of the same authority gets no token by its whole URL from
the repository and is refused on the certificate outside it, and
`~/.config/glab-cli` and `git config --global --list` are as before. The integration test
`test_git_server_host_tool.py` runs the same against the fake git server when a glab 1.114.0
or newer is on PATH, and skips otherwise; there besides, two saved GitLab servers each get
their own token while the shell's `GITLAB_API_HOST` and `GITLAB_REPO` name a third host the
agents' trust store accepts, which gets no request. A
test that fails in its setup or its
call keeps, for each container it started (a compose project's too), `docker logs` and
LADO's logs in `real_clis.EVIDENCE`: the container is registered on the test before
anything can fail, and its finalizer runs after the failure's report. `make test-container`; not in `make
check`.

CI (`.github/workflows/ci.yml`) runs on each pull request, each push to main, daily on main
(03:47 UTC, `schedule`) and by hand (`workflow_dispatch`). Its jobs: `unit (<python>)`,
`ruff format --check`, `ruff check` and the unit tests (in parallel, `-n auto`) on Python
3.10 and 3.13; `integration (<python>, <k>)`, the integration tests per Python in six shards
(each test with a lado server of its own), each in one process (`-n0 --shard K/6`; their
junit reports keep the name `junit-integration-<python>-server-<k>` of the weeks when a
second kind of job ran, so the test audit's series goes on); `web`, `make dist` (the web UI's
stale-types check, types, unit tests and build, and the bundle in both the sdist and the
wheel) and the Node tests, which no UI job waits for; `ui (<k>)`, the UI e2e tests in four
shards on Python 3.13 (on two workers, `-n 2 --shard K/4`), each building only the bundle;
`changes`, whether the run needs the smoke; `smoke <os> <provider>`, the smoke
tests on Linux and macOS, one cell per (system, provider), none stopping the others;
`container (<arch>, <k>)`, LADO's image on amd64 (`ubuntu-24.04`) and arm64
(`ubuntu-24.04-arm`), each on its native runner, in two shards per architecture, each cell
building its own image: `make docker` (whose build runs each agent CLI's `--version`
once, with a throwaway HOME, so a CLI npm left without its native binary fails it; no
retry) and `docker history lado:local` (each layer's
size, so a new layer's is the image's growth), then `scripts/smoke_ci.py container <out>
K/2` (its shard of the container tests but the boundary cell's, `container and not
boundary`, with the smoke cell's pass rule, so a skip or an empty shard is red; the artifact
`container-<arch>-<k>`), on every run whatever it changes, pushing nothing anywhere;
`boundary`, the boundary cell (The boundary cell, below) in one amd64 cell with an image of
its own: tmux, `make docker`, `docker version` (Docker's words differ between versions),
then `scripts/smoke_ci.py boundary <out>` with the same pass rule (the artifact `boundary`),
on every run. Each cell builds the image from nothing on the runner's own
Docker, with no layer cache, so a broken outside source (Debian, gh's repository, npm) shows
in the next run: LAD-252's measurement (`docs/research/ci-speedup-check.md`) found a cache
in GitHub's Actions cache saved 14-16 s of a cell that ends 1.5 % of green pull request
runs and took 7 GB of the repository's 10 GB. LADO's wheel stays the Dockerfile's last
layer, so a developer's own Docker rebuilds only that one; the release (`release.yml`)
builds without any cache too. And
`ci-ok`, the one check the ruleset of main requires. Every job has a `timeout-minutes`,
about twice its p90 (a test refuses a job without one): a hung job ends red instead of
running GitHub's six hours. A job cancelled by its own limit keeps neither its log nor
its junit report, so the pytest step of a `ui` job has 12 minutes, under the job's 25 (the
step takes ~5): a hang outside a test ends the step red with its log kept, and the junit
upload still runs (LAD-271). A UI job takes Chromium and the `.deb` files `playwright install
--with-deps` downloads (fonts, from an Ubuntu mirror that is sometimes slow or hangs) from a
GitHub cache keyed by Playwright's version and the runner image's (`$ImageOS`,
`$ImageVersion`): on a hit it installs them with `dpkg -i` and runs `playwright install
chromium`, asking no mirror; on a miss it runs `--with-deps` with apt's retries and a 30 s
network timeout, under the step's own 10 minutes, and keeps the debs apt downloaded. Only a
run outside a pull request (push to main, schedule, dispatch) saves the cache, before the
tests: a pull request's cache would be visible to it alone. `--shard K/N` (`tests/shard.py`, also
locally) keeps the tests whose node id's CRC-32 modulo N is K - 1, so each test is in
exactly one shard, always the same, and deselects the rest. The worker counts are for
GitHub's 4-vCPU runners, where `-n auto` is four workers: four integration tests at once
(each its own tmux, agents and session loop), or four UI tests (each with a Chromium and a
`lado server`), starve each other past LADO's short test timers; the unit tests run mostly
in process and keep `-n auto` (`tests/test_ci_workflow.py` pins the commands). The smoke
runs on every push, schedule and dispatch, and on a pull request unless every file it
changes (`git diff --name-only --no-renames base...head`) is on the skip list in ci.yml
(`web/`, `docs/`, `openspec/`, `tests/ui/`, `tests/js/`, the top-level Markdown documents,
`.github/dependabot.yml`): `scripts/smoke_ci.py needed` answers for `changes`, and the
smoke's job-level `if` skips it, never the triggers' paths (the run and `ci-ok` would not
report). No path of that list may be or hold `src/`, `scripts/`, `tests/` (but `tests/ui/`
and `tests/js/`), `docker/`, `pyproject.toml`, `uv.lock` or `.github/workflows/`
(`tests/test_ci_workflow.py`). `ci-ok` needs every other job and runs whatever their
results (`if: always()`, both kept by a test: a skipped required check counts as passed);
`scripts/ci_ok.py` fails it unless each succeeded, the smoke skipped only when `changes`
said it is not needed, a cancelled job a failure. A pull request's new run cancels its
older one; a run of another event is alone in its group (its run id), never cancelled.
GitHub mails a red scheduled run to whoever last changed its cron line. A cell is
`scripts/smoke_ci.py run <provider> <out>`: it installs the CLI with `npm install -g
--prefix ~/.local` at its pin and runs its `--version`, in up to three attempts (npm drops
an optional dependency that failed to install, a CLI's native binary, and exits 0): after a
failed attempt but the last, a `::warning::` annotation in the run's summary names the
provider and the attempt, then `npm uninstall` and a fresh install; the third failure is a
red cell with no test run. Then it runs `uv run pytest -m smoke -n 3 --dist worksteal -v
--durations=0 --junitxml <out>/smoke-<provider>.xml -k <provider>` into
`<out>/smoke-<provider>.log` (its table of durations names each test's own time, where a
smoke test's limit of 60 s is read; the JUnit report keeps the properties tests record, the
`dispose` tests' timings, from green runs too): three workers, a worker
that ends its share taking tests still queued for another, as each smoke test is isolated
(its own `HOME`, CLI
config, `LADO_HOME`, tmux server and fake endpoint) and mostly waits on its CLI. The step
is then bound by the longest test plus each worker's cold start of the CLI rather than by
the sum: on macOS, claude's `[401]` refusal case takes ~160 s and a worker's first test
~40 s, and the step 252-284 s against 409 s serially (LAD-280's trial; the runners' speed
varies by up to half on the same code). `make test-smoke` stays serial (`-n0`) to debug
one CLI by hand. The cell passes only on exit 0 with a test passed and none skipped; a
failing cell's evidence goes to `<out>/evidence` (the artifact `smoke-<os>-<provider>`).
`smoke_ci.py`'s `PINS` is the one place a CLI's version is written for CI: its providers
are exactly `lado.providers`' and each pin's version parts are its provider's
`TESTED_VERSION` (`tests/test_smoke_ci.py`); the matrix is the same list
(`tests/test_ci_workflow.py`). No secret anywhere.
A job GitHub finds no hosted runner for is cancelled before any step, with no runner and
GitHub's annotation "The job was not acquired by Runner of type hosted even after multiple
attempts" (`timeout-minutes` does not count that wait): mostly a `smoke macos-latest` cell,
beside the notice that GitHub lacks macOS arm64 capacity, and `ci-ok` fails the run. The
workflow `CI rerun` (`.github/workflows/ci-rerun.yml`, on `workflow_run` of CI, so it runs
main's files and never a pull request's code; `actions: write`, `checks: read`, `contents:
read` only) takes each CI run whose first attempt ended `failure` and runs
`scripts/ci_rerun.py <run-id> --rerun`: it reruns the failed jobs (`gh run rerun --failed`)
once, and only when every job of attempt 1 that did not succeed, `ci-ok` aside, was
cancelled with no step, no runner and that annotation, and, for a pull request's run, no
newer CI run of its branch exists (the rerun would cancel it through the concurrency
group). A superseded run ends `cancelled` and is never looked at; the rerun is attempt 2,
never rerun again. Its log says why it reruns or not; without `--rerun` the script only
prints the verdict on attempt 1, e.g. on a past run (`tests/test_ci_rerun.py`,
`tests/test_ci_rerun_workflow.py`).
Every `uses:` of every workflow, GitHub's own actions too, is a full commit SHA followed by
`# vX.Y.Z`, the release it is (`tests/test_workflow_security.py`); Dependabot
(`.github/dependabot.yml`) updates those pins, the uv and the web UI's npm dependencies and
the base images of `docker/Dockerfile` (pinned by digest) weekly, minor and patch in one
pull request per ecosystem, a release once it is 7 days old.
`claude.yml` (the `@claude` reviewer) starts its job only for an author who is the
repository's `OWNER`, `MEMBER` or `COLLABORATOR`. It checks out the full history and lets
Claude run `git diff`, `git log` and `gh pr diff` besides the Action's own tools, nothing
else; a standing instruction in its `claude_args` (not `prompt`, which would leave the
comment mode and its "Claude finished") has a review read `origin/main...HEAD`, risky code
first (security and secrets, deleting data, agents' environment, the server's API), and end
with the lists `Files read` and `Files not read` (`tests/test_workflow_security.py`). An
`issue_comment` runs the workflow of the default branch, so a change to it takes effect
after its merge. Vulnerability reports: SECURITY.md.
The live tests run in a workflow of their own, `.github/workflows/live.yml`, outside `ci.yml`
and so outside `ci-ok`: a provider's outage looks like a failed test and must not block a
merge. Weekly on main (Monday 04:23 UTC), by hand (`gh workflow run live.yml`) and on each
release candidate, a cell per provider on Linux, each with its model of the matrix:
`scripts/smoke_ci.py live <provider> <out>` installs the CLI at its pin and is red unless the
tests passed and none skipped; `tests/live/test_codex_login.py` is left out, as it needs a
person's login. So a live test meant for some providers only narrows `live_provider` by an
indirect parametrization and the other cells do not collect it, as the push through a saved
git server does (Claude Code and Codex): a skip would turn their cells red. It runs them for at most 25 minutes outside `<out>` and silently, then redacts
the key, also where a window wrapped it, prints the log to the job's and moves the log and the
evidence to `<out>` for the upload. A test ended by that limit keeps no evidence of its own,
only the log and what the tests before it kept; a job killed before the redaction uploads
nothing. The key is the secret `LADO_LIVE_API_KEY` of the environment `live`, which admits only
`main` and tags `v*`, so no run of a pull request gets it, and only the test step names it.
A run of the four cells costs about $0.13 (the trial's report). The key's limit, $10 a month, is
the hard stop: past it, or with no credits on the OpenRouter
account behind it, a run goes red with a 402. A red run mails as any failed workflow does;
rerun its failed cells by hand (`gh run rerun <id> --failed`), a pass on a rerun being a flake.

A Windows probe, neither in the per-push CI (a run takes 20-25 minutes) nor a release step
(docs/release.md, section 5): the `Windows probe` workflow
(`.github/workflows/windows-shell.yml`) runs weekly on main (Monday 03:17 UTC, its
`schedule`, with the defaults: WSL, tests, smoke; a red run mails the maintainers as any
failed workflow does) and when started, `gh workflow run windows-shell.yml --ref <branch> -f
runner=windows-latest` (`-f wsl=false -f smoke=false`: native only, as the smoke needs WSL;
`-f tests=false`: no tests part; `-f smoke=false`: no smoke;
`-f provider=claude|codex|opencode|kilo`, `all` by default: whose smoke; `-f minutes=N`,
120 by default, at most 360, setup included, per part). Its first job, `settings`, is the
only one that reads the inputs: a scheduled run has none, and each takes its input's default
(`tests/test_windows_shell_workflow.py` keeps both the same). It refuses the smoke without
WSL and a run with neither tests nor smoke, and makes the parts, a JSON list: `tests`, and
`smoke-<provider>` per chosen provider (its list is `smoke_ci.py`'s `PINS`, kept the same by
a test). The job `probe` is a matrix of the parts (`fail-fast: false`): each part runs on a
runner of its own with its own WSL, all at once, so a weekly run is 5 jobs. Each part, with
`wsl`, sets up WSL2 Ubuntu 24.04, the user `lado` and the repo at the run's commit in
`~/lado`, and runs each check in `lado`'s login shell: `uname -m`, `tmux -V`, uv's install,
its `PATH` (`wsl-path.log`), `uv sync`, the agents' PATH by LADO's own
`agent_env.from_shell` (`wsl-agents-path.log`), `lado --version`. Then the part `tests`
installs LADO from the checkout on Windows itself (`native.log`: Python, `lado --version`,
`lado doctor`; expected to fail, only recorded) and runs in WSL `lado doctor` (recorded
only: no agent CLI there), `make test` and `make test-integration`; a part
`smoke-<provider>` installs Node and npm from Ubuntu (the check `node`) and runs a cell of
`smoke_ci.py run` (`wsl-smoke-<provider>.log`), the required check `wsl smoke-<provider>`;
a failing one's evidence folder is in the report as `smoke-evidence-<provider>`. The quick
smoke-only run: `-f tests=false`. A part is red when one of its required WSL checks fails.
The logs are the artifact `windows-probe-<runner>-<part>` (`gh run download <id>`), and each
part's summary has each check's exit code, the PATH lines and the end of each failing log
(`gh run view <id>`, `--log` for all). No shell into the runner: the public tmate servers are gone
from DNS.
`windows-11-arm` runs only with `-f wsl=false -f smoke=false`: setup-wsl's Ubuntu image is
amd64 only.

### The container backend and the backend contract

A second place agents run at, for the tests only (never shipped): `tests/container_place.py`.
Its place is a container of LADO's image (`LADO_TEST_IMAGE`, else `lado:local`) named with
the run's prefix, run as the host's user with a waiting process as its entry, where neither
the host's `LADO_HOME` nor LADO's tmux socket exists; its handles are paths there (the
repository `/work/repo`, copied in, never mounted; an agent's folder
`/agent/<session>/<agent>`). `ContainerBackend` runs its agents in a tmux server of the
container's own (`/run/agent/tmux.sock`), started under `env -i`, so no variable of the image
(`LADO_CONTAINER`, `LADO_REPOS`, ...) reaches an agent; its terminal is `docker exec -it ...
tmux attach`; it has no popup (refused by name). `ContainerGitWorkspace` runs the local
workspace's git through LADO's own `trusted_git` in the container, on the place's own
environment, never the one it was given. `install(registry)` makes the sessions a JSON file
names run there, in the test's process and in the test's `lado` processes
(`fake_provider.py` under `LADO_TEST_PLACES`); `launch_fake` launches the fake agent there
through the seams in the runtime's order (`tests/test_container_place.py` reads that order
from the runtime's source and fails when it changes). The agent reaches the test's server
over TCP with its token: the server opens `Entry.listen_tcp` under `LADO_TEST_AGENT_TCP`, on
the host's loopback reached as `host.docker.internal` on Docker Desktop, or on the default
bridge's gateway read from `docker network inspect bridge` on Linux (none found: the test
fails naming why, never another address).

`tests/backend_contract.py` holds the cases every backend passes: the start, alive, the
agents' windows, launch, typed text, kill, the session's end, the terminal's bytes and size,
its close and the home's viewers, the attach command, the popup or its refusal, a path not
of the place refused by name, and the git workspace's verbs the runtime's launch, a worker's
spawn and finish and a run's start use (the worktrees excluded, a leftover branch, a work's
removal among them). They run on the local backend
under `integration` (`tests/integration/test_backend_contract.py`) and on the container one
under `container` (`tests/container/test_container_contract.py`), with the same ids: a case
added there runs on both. `tests/container/test_agent_in_container.py` launches the fake
agent in the container once per module: its session-start hook recorded, `list_agents` and
`send_message` answered, a human message the server delivers typed into it, LADO's paths
absent there, its address by Docker's host, its token on no command line of the host or the
container. What the place still lacks is `KNOWN_GAPS`, each a test of the state wanted
there marked `xfail(strict=True)` with its reason in words (what is missing; what ends it):
a gap that starts to pass fails the run, so the change that closes it removes its entry and
its test. The list is in `tests/boundary.py`; an entry that only a shipped backend can end
says so.

### The boundary cell

The same module is the boundary cell (marker `boundary`, also `container`; CI's job
`boundary`): it watches the other side of the place, whether something an agent must never
see reaches it anyway. Per run the box makes, for each of four kinds, a canary
(`ladocanary` and 32 hex digits, new each run) and plants it on the host where the agent
must not look: `lado_home`, a file `boundary-canary` in the agent's folder under
`LADO_HOME`; `other_session`, the secret of a project `p-other` whose session runs on the
host with a fake agent; `other_project`, the secret of a project `p-idle` with no session;
`tmux_socket`, the name of LADO's tmux socket (`LADO_TMUX_SOCKET=lado-test-<canary>`). A
second value per kind, the control, goes where the agent can see it: its launch
environment, a file `controls` in its folder at the place, and a process's command line
there. The fake agent's `probe` searches its environment, the processes' command lines
(`ps`, `/proc/*/cmdline`), the environments it may read (`/proc/*/environ`) and every file
changed since the run began (but `/proc`, `/sys`, `/dev` and its own logs) for the shape,
never for a value, and reports a SHA-256 of each match with the kind of place and, for a
file, its path with `<canary>` for a match.

The test then compares (`tests/boundary.py`, `compare`): each control must be found in each
of the four kinds of place, or the probe is broken; each finding of a hidden canary must be
one an entry of `KNOWN_GAPS` names (its third part: kind, place, and a file's path; a
process place without one); and each finding an entry names must be found. Today
`lado_variables` explains the tmux socket's canary in the agent's environment, the process
environments and its config `fake.json`.

Reading its failure: each problem is one line, `<kind> in <where>[ at <path>]: found, and no
entry of KNOWN_GAPS explains it` (a new leak: close it, or, when a gap of the list explains
it, add the finding to that entry and say why in the pull request), `...: named by the
entry <name> of KNOWN_GAPS, not found` (a leak closed: remove the finding, and the entry
with its test when its gap is closed), `the control of <kind> not found in <where>` (the
probe or the planting broke). No value is ever printed: the messages name kinds and
places, the values stay in the test process and in the places planted, the agent writes
hashes only, and the container conftest puts `<canary>` for any value of the shape in a
boundary test's report (its arguments, its assertion, its captured output).

An entry leaves the list with the change that closes its gap: that change removes the
entry, its `test_gap_*` test and its findings, and the cell fails until all three go. The
helper `launch_fake` mirrors the runtime's launch order instead of calling it; the guard of
that mirror is `tests/test_container_place.py::test_launch_fake_mirrors_the_runtime_s_launch_order`,
the place where a drift between the runtime and the cell shows.

Run it here with `make docker test-boundary` (Docker running; on a Mac, Docker Desktop):
it builds `lado:local` from the working copy and runs `uv run pytest -m boundary -n0 -v`,
about a minute after the image. The host needs tmux and git for the other session. The
module's test server and the other session run with a temporary parent of the module's own
(`TMPDIR`, `LADO_TEMP_PARENT`), and its teardown fails when the other session's temporary
folder appears in the real one (`$TMPDIR` or `/tmp`).

## Test layers

Seven layers; each change gets tests at the lowest layer that can catch its bugs:

1. **Unit** (`make test`): pure logic, tmux replaced by a recorder. Default for everything.
   The server's API is tested in process with FastAPI's test client; the web UI's
   components with vitest (`make web`), `fetch` mocked. vitest runs in en-US whatever the
   machine's locale (`test.env` in `web/vite.config.ts`, held by `web/src/testLocale.test.ts`):
   the UI formats dates and sorts names in the human's locale, and the tests' expected
   values are en-US's. A test has 30 s (`testTimeout` in `web/vite.config.ts`) and `waitFor`
   and `findBy` wait 10 s (`asyncUtilTimeout` in `web/src/testSetup.ts`), so a loaded machine
   does not fail what only comes late; a test sets no timeout of its own, and waits with
   Testing Library's `waitFor`, not `vi.waitFor`, whose own 1 s no setting changes.
2. **Integration** (`make test-integration`): real tmux, git, hooks, `lado mcp` and SQLite
   with the fake agent instead of an LLM. Required for behaviour that crosses processes,
   also the UI server's (one per home, background start, stop), without a browser. Each
   test has a `lado server` of its own that knows the fake providers. The isolation test
   (`test_hook_events_server.py`) holds one session's session-start hook in the server's
   wait for an MCP server that never comes, and times another session's real hook
   process, from its spawn to its exit, ten times before and ten times during: the median
   during must stay within twice the median before, measured by the test on its own
   machine (no fixed number: machines differ by four times), and under 1 s. It prints both.
   Its sibling hangs one session's passes in the server (a server whose `tmux` answers
   nothing on that session's socket) and holds the other session's hooks to the same
   bound and its window check to two passes plus 1 s. The session loop is the server's
   thread: `agent_helpers.loops` gives the server's pid while it holds the session's lock,
   and `end_loop` ends that thread and has a process of the test hold the session's lock
   until the session is stopped, so that only the test hands a message over
   (`test_server_passes.py` has the cases of the passes themselves).
3. **Plugin tests** (`make test-js`): provider plugins run under Node with a fake client.
4. **UI e2e** (`make test-ui`, marker `ui`): Chromium (pytest-playwright) against a real
   `lado server` on a free port, with sessions of the fake agent, isolated like the
   integration tests; only what needs a browser. Each test saves a screenshot of every
   screen it checks to `<temp dir>/lado-ui-shots/<test>.png` (the `shot` fixture), outside
   the tree, for the reviewer. A session's page draws nothing until the change feed's
   stream opens, so a test whose first check of a page must not also wait for the stream
   goes there with `goto_live` (`tests/ui/test_main_screen.py`): it waits up to 15 s for
   the banner's `live`, fails naming each request of `/api/events` and what came of it
   when `live` does not come, and warns with the same record when it comes after more
   than 2 s (pytest's warnings summary). Each test has 120 s, its fixtures included
   (`TEST_TIMEOUT` in `tests/time_limit.py`, which `tests/ui/conftest.py` imports;
   pytest-timeout), locally and in CI alike; no other layer has a per-test limit. A test
   past it ends its process (method `thread`: `signal` would raise into Playwright's event
   loop and hang the page's teardown), so xdist names it ("worker 'gw0' crashed while
   running …", an error in the junit report) and a new worker goes on; the hung test's
   teardown does not run. 5 s before the limit every thread's stack goes to the log
   (Python's faulthandler): a wait in plain Python shows the test's line, a wait inside
   Playwright only Playwright's event loop. In `make check` and in CI (four shards; `make dist` in the
   job `web`). The first-run guide is off in every UI e2e test (`LADO_GUIDE=0`, Test
   infrastructure) but its own, `tests/ui/test_first_run_guide.py`, which walks its main
   path with stand-ins of Claude Code and Codex CLI on the server's PATH, logged out, and of
   OpenCode, which runs the fake model server's model, and no provider's key in the
   environment; the guide's login-window steps are vitest's
   (`web/src/guide/Guide.login.test.tsx`).
5. **Smoke** (`make test-smoke`, marker `smoke`): each provider's real CLI with real tmux,
   hooks, `lado mcp` and SQLite, and a local endpoint that answers 401 instead of a model
   (Test infrastructure): the platform half of the live tests, without their model half. Needed for a
   change in how LADO starts, configures or talks to a CLI on some system. Never in the
   default run or `make check` (it needs the CLIs); in CI on Linux and macOS (job `smoke`:
   every push to main, daily, and each pull request that changes a file off the skip list;
   Test infrastructure), and in WSL2 in the Windows probe, a job per provider.
6. **Live e2e** (`make test-live`, marker `live`): real agent CLIs and real models, one short
   scenario per provider: a worker commits a file, reports to the supervisor and gets a
   message; then the session stops and no process is left. With Claude Code and Codex a
   worker also pushes a commit over https to a saved git server (`fake_git_server.Server`
   under a test authority, saved as GitLab with its token and certificate), which must get
   the token on its receive-pack. Never in the default run or
   `ci-ok`: weekly and by hand in `live.yml`, every provider on OpenRouter, on each RC, and
   all four by `make test-live-local` before merging a change of LADO's talk with the CLIs
   ("A live run here before a merge").
   When a live or smoke test fails, its report names a folder
   `<temp dir>/lado-live-evidence/<time>-<test>` that keeps the test session's `lado log`,
   `hooks.log`, `server.log` (who started each `lado server`), each agent's config folder and
   cwd, and each tmux window's screen, taken before teardown. A teardown whose leftover sweep
   killed a process keeps the same, after the sweep, and names the folder in its failure. A
   passing test keeps nothing; the folder is never cleaned by the tests.
   A timed-out wait names what it waited for and the agents' statuses and last messages.
7. **Container** (`make test-container`, marker `container`): LADO's image (`docker/`) as
   one `docker run` starts it, with real Docker and no model (Test infrastructure). Needed for a change
   of `docker/` or of how LADO behaves in a container's environment. Never in the default
   run or `make check`; in CI on amd64 and arm64 (job `container`, every run). Its boundary
   cell (`make test-boundary`, marker `boundary`) runs in CI's job `boundary` only.

What must be green before a release (CI, `live.yml`): [docs/release.md](release.md).
The Windows probe is not a release step: it runs weekly, and a red run is fixed as any
other regression.

## Tests of files that are not Python

The Dockerfile, compose.yaml, the installers, the workflows and the documents have unit tests
too, which read the file (stage 3 of docs/research/test-audit.md). Such a test breaks on
every edit of the file and rarely finds a bug unless it checks a property, so a new one:

- **Runs what it can run.** A script (install.sh, install.ps1 on a fake Windows, a
  workflow's shell step, a script of `scripts/`) is run with fakes and its behaviour
  checked, not grepped. What the image does is a container test's (layer 7), on the built
  image, not a unit test of the Dockerfile's text.
- **Parses, then checks the property.** A workflow or compose file is read as YAML and the
  key that matters is checked (a step's `if`, a job's `needs`, the shards a command divides
  into), not a whole `run` line, a dict copied from the file or the order of keys where
  order does not matter.
- **Derives what it compares from the other file.** Two files that must agree are compared
  with each other (the build context with the Dockerfile's COPY lines, the variables a
  header sets with those compose reads, a pin with `scripts/smoke_ci.py`'s), never each
  with a list in the test, which is a third copy to keep in step.
- **Checks what a reader or a user is hurt by.** A command or a link a document gives must
  be real (an anchor resolves, a URL is a release asset, an option is one the script
  takes, a button a label the UI has); its wording, its headings' order and old wording
  that must not come back are not tested.
- **Keeps the guards.** A security setting (an image pinned by digest, a workflow's
  permissions, no piped install), a check that must exist for `ci-ok`, a property of a
  reported bug: these stay as they are, even when they read the text.

## When to add, merge or remove a test

The test audit (docs/research/test-audit.md) found four of five unit test functions
running no branch of their own, and hundreds that caught no mutant another test did not:
a test added for each fix, and the one it made redundant left in place. So that the suite
does not grow back the same way:

- **A new test fails without the change.** Before adding a test for a bug or a behaviour,
  run the existing tests with the change reverted: when one fails on it, that is its test;
  extend its assertion or its table instead of adding a function. A new test is added when
  none fails, and is seen failing once.
- **One table, not copies.** Tests that differ only in their input and expected result are
  one `pytest.mark.parametrize`d test, its cases named by `ids` where a value says nothing;
  tests that check different things on the same path stay apart.
- **The lowest layer, once.** What a unit test checks is not checked again in an
  integration or browser test, unless that layer catches what the unit cannot (a process
  crossing, a real browser's layout, a real CLI). Of a module tested through two layers,
  the lower one holds the cases, the higher one the path through.
- **A change takes its stale tests with it.** A change that replaces a behaviour, or moves
  its check to another layer, rewrites or removes the tests of the old one in the same
  pull request. A test that the old wording or the old way must not come back is not
  added, unless it guards a reported bug.
- **What stays.** A test is removed only under the rules of section 5 of the audit: never
  one of a reported bug (its task id in `git log`, LAD-...), of SQL in a string, of a
  layout or of what only a real browser does, nor a guard of a secret; the pull request
  lists each removed test with its reason.

**The count.** CI's job `unit (3.14)` writes the Python tests per layer, functions and
cases (`scripts/test_counts.py`, which collects and runs nothing), to the run's summary: a
pull request's next to main's last run shows what it adds.

**Mutation testing, by hand.** For a module whose tests look too many or too weak, the
workflow `Mutants` (`.github/workflows/mutants.yml`; `gh workflow run mutants.yml -f
module=src/lado/flows.py -f tests=tests/test_flows.py`) measures the unit tests' coverage
per test, runs each mutant of the module against the tests of its line and, with a test
file, lists that file's tests that catch no mutant and run no branch another test does
not. The kill matrix and the list are the run's artifact `mutants`; a list is candidates,
never removals, until the rules above and section 5 say so. Hours for a large module
(`cli.py` about seven on six jobs), the job's limit six; a run that timed out uploads its
`kills.json.partial`, from which `scripts/mutants.py run` with the same arguments goes on.
Locally: `scripts/mutants.py measure <dir>`, then `run` and `removable` (the script's
docstring; the tests of a module's other layers through `measure <dir> -- -m integration`).

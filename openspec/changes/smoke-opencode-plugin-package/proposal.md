Task: LAD-343

## Why

Symptom: since 2026-12-01 (main 0470eb52, CI run 46602332354 with both attempts, then main
3ef0399a, run 46629854910) the cells `smoke ubuntu-latest opencode` and `smoke macos-latest
opencode` are red: 14 of 15 OpenCode smoke tests fail with "timed out after 120s waiting for
the supervisor to be idle", the supervisor `blocked` with "Waiting for an answer in its
terminal: no sign from it 45 s after its start". The evidence's screen of OpenCode is blank:
the TUI never drew and LADO's plugin never signalled. `ci-ok` is red on every pull request
that changes code. On the last green main (4626451a, run 46575930572, 04:28 the same day) the
same tests took 20-49 s each. Nothing that LADO controls changed between the two: only
documents in the code, the same runner image, Node, npm and `opencode-ai` 1.18.35.

Cause, measured by the analyst in LADO's container (Linux, OpenCode 1.18.35, a fresh `HOME`,
LADO's plugin in the global config):

- Any `plugin` entry makes OpenCode install `@opencode-ai/plugin@<its own version>` into its
  config folder (`$XDG_CONFIG_HOME/opencode`: `package.json`, `package-lock.json`,
  `node_modules`) before it draws its TUI. LADO's config always has a plugin entry (as
  `src/lado/providers/opencode.py` already notes for a closed network).
- In a fresh home that install now takes about 60 s to the first screen: about 12 s of
  network (the packages, 51 MB, are on disk by then), then about 50 s of OpenCode at 100 % of
  a CPU with up to 6 GB of memory, writing nothing. The same tree takes plain `npm install`
  6 s.
- A second start in the same home takes 2 s; so does a first start whose config folder got the
  package from plain `npm install` beforehand (all three files; `node_modules` alone is
  installed again).
- Each smoke test has a home of its own, so every OpenCode smoke test pays the install, three
  at a time on one runner (`-n 3`): over the 45 s of "no sign" and the test's 120 s.

What made the install slow overnight is not established: none of LADO, the runner, Node, npm
or OpenCode changed; the npm registry published new versions of the plugin's optional peers
`@opentui/core`, `@opentui/solid`, `@opentui/keymap` and `@opentui/react` (0.9.12) on
2026-11-30 21:02 UTC, a likely but unproven trigger. The task's hypothesis (a network fetch
hanging under npm's 5 s and 0 retries, or models.dev) is ruled out: the smoke's agents run
without those npm switches (their model is not on a model server), and the time is spent on
the CPU after the downloads.

Options weighed:

- A (taken): the smoke gives OpenCode's config folder the package ahead: once per pytest
  worker it runs plain `npm install @opencode-ai/plugin@<installed OpenCode's version>` into a
  folder of its own, and copies that folder into each OpenCode smoke test's config folder.
  Long-term cost: a fixture of about 20 lines and npm needed where the OpenCode smoke runs
  (it is already: OpenCode installs through npm); the smoke no longer covers OpenCode's first
  start in a fresh home, which only the live tests and users then meet (see Out of scope).
- B: give the agent more time (LADO's 45 s of "no sign", the test's 120 s). It hides the cost
  instead of naming it, every test still burns a minute of CPU, and the cell nears CI's
  40-minute ceiling with three workers.
- C: LADO itself installs the package into the user's OpenCode config folder before the
  first agent. It writes into the user's agent config (Design principles: "Never touch the
  user's global agent config") and changes the product in a hotfix; the human chose to keep it
  out of this change.

## What Changes

- `tests/smoke/conftest.py`: a fixture made once per pytest worker installs
  `@opencode-ai/plugin` of the installed OpenCode's version with plain npm into a temporary
  folder; `smoke_provider` copies that folder's `package.json`, `package-lock.json` and
  `node_modules` into the test's `<home>/.config/opencode` for the provider `opencode`. A
  failed install fails the test with npm's output.
- `src/lado/providers/opencode.py`: the comment over `NPM_SWITCHES` gains the online cost of
  the install measured here (about 60 s in a fresh home, CPU-bound, 2 s once the package is
  there), so the next reader of the provider finds it. No code changes there.
- `docs/testing.md`: the smoke paragraph says that OpenCode's config folder gets its plugin
  package ahead, and why.
- `BACKLOG.md`: an entry for the users' side: the first OpenCode agent on a machine takes
  about a minute and shows `blocked` after 45 s while OpenCode installs its package.
- A requirement in continuous-integration says what the smoke does.
- Neither a minor nor a patch of its own: tests and docs only, users see nothing, so no
  CHANGELOG.md line, and no API, schema, MCP, CLI or UI change.

## Scope

- `tests/smoke/conftest.py`, the comment in `src/lado/providers/opencode.py`,
  `docs/testing.md`, `BACKLOG.md`, the continuous-integration spec.

## Out of scope

- LADO preparing the package for users, or a longer wait or another status at OpenCode's
  first start (options C and B for the product): a product change the human kept out of the
  hotfix; recorded in `BACKLOG.md` with the measurements.
- The live tests (`tests/live/`): they share `real_clis.own_home` but run weekly and by hand,
  outside `ci-ok`, with their own longer waits; they keep meeting the first start as users
  do, which is the one place it stays covered.
- Kilo: its smoke cells stay green on the same runs, so its start is not affected; nothing
  changes for it.
- The npm switches of a model server's agent (`server_env`): unchanged; with the package in
  the folder the smoke's agents on a server get none, as a user's do once the package is
  there, and `tests/test_providers.py` keeps proving both branches.
- Finding which registry change made OpenCode's install slow: it is upstream's, and the fix
  does not depend on it.
- `src/lado/hooks.py`, `mcp_server.py`, `mcp_stdio.py` and the hook events of `providers/`
  (the neighbouring session's epic M1): untouched.

## Acceptance criteria

- AC-1: Every OpenCode smoke test starts with `<home>/.config/opencode` holding
  `package.json`, `package-lock.json` and `node_modules/@opencode-ai/plugin` of the installed
  OpenCode's version, installed by npm at most once per pytest worker; the other providers'
  homes are unchanged.
- AC-2: The fix is shown to reach the cause: with the copy left out, the first start of
  `test_a_session_starts_takes_messages_and_stops[opencode]` takes about a minute to the
  supervisor's first sign (the build report quotes the time from LADO's log); with it, a few
  seconds. The probe is not committed.
- AC-3: A failed npm install fails the OpenCode smoke test with npm's output; it never skips
  or runs the test without the package.
- AC-4: `make test-smoke PROVIDER=opencode` passes locally, and so does
  `uv run pytest -m smoke -n 3 --dist worksteal -k opencode` (the cell's command), each exit
  status read (not piped).
- AC-5: `make lint`, `make test` and `openspec validate smoke-opencode-plugin-package --strict`
  pass; the pull request's CI is green with `smoke ubuntu-latest opencode` and
  `smoke macos-latest opencode` on their first attempt, and `ci-ok` green.

## Impact

- `tests/smoke/conftest.py`, `src/lado/providers/opencode.py` (a comment), `docs/testing.md`,
  `BACKLOG.md`, the continuous-integration spec.
- Users: nothing changes.

## Decisions for the record

- Scale hotfix: a defect with a clear symptom that blocks every code pull request; review by
  precision.
- Plain npm, not a first run of OpenCode, fills the template: 6 s instead of a minute, and the
  result is the folder OpenCode itself accepts (checked: a start takes 2 s).
- The version is the installed OpenCode's (`opencode --version`), pinned exactly: OpenCode
  installs the plugin of its own version, so the smoke follows `smoke_ci.py`'s pin with no
  second place to update ("One source of truth").
- Once per pytest worker (a session-scoped fixture, `tmp_path_factory`), copied per test: each
  test keeps a home of its own that it may change, and three installs of 6 s cost less than a
  lock shared between workers.
- npm runs with a cache folder inside the template's temporary folder, never the user's
  `~/.npm`, so a local run leaves nothing outside its temp folder.
- In `smoke_provider`, beside the global config it already writes into the same folder, and
  only for `opencode`: every OpenCode smoke test goes through it; Kilo does not need it.
- A failed install fails the test, never a skip or a run without the package: a skip would
  turn the cell red with no reason given, and a run without it would bring the minute back
  silently ("No silent drops").
- No new unit or integration test: the cause is the real CLI's install time, which only the
  smoke meets; AC-2's probe shows the fix reaches it.

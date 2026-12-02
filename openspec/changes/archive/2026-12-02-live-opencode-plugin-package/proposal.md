Task: LAD-346

## Why

Symptom: on the release candidate 0.50.0rc1 (main 71a146be, live.yml run 46726373550, both
attempts) the cell `live opencode` is red: all 5 OpenCode live tests fail with "timed out
after 60s waiting for the supervisor to be idle", the supervisor `blocked` with "Waiting for
an answer in its terminal: no sign from it 45 s after its start". The evidence's screen of
OpenCode is blank. The other cells (Claude Code, Codex, Kilo), CI and the smoke on Linux and
macOS are green on the same commit. The scheduled live run of 2026-11-30 (bf4d0bd1, run
46454618983) with the same OpenCode 1.18.35 passed the same 5 tests in 187 s.

Cause, confirmed by the analyst in LADO's container (Linux, OpenCode 1.18.35, a fresh `HOME`
and XDG folders, a `plugin` entry in the global config), the one found in LAD-343 for the
smoke:

- a first start in a fresh home: 57 s to the first screen, while OpenCode installs
  `@opencode-ai/plugin` of its own version into `<home>/.config/opencode` (`package.json`,
  `package-lock.json`, `node_modules`);
- a second start in the same home, the package there: 3 s;
- a fresh home without a `plugin` entry: 3 s.

LADO's config of an OpenCode agent always has a plugin entry, and every live test gets a
home of its own (`real_clis.own_home`), so each of the 5 tests pays the install. On a runner
it takes longer than the test's 60 s wait for the supervisor. LAD-343 gave the package ahead
to the smoke only; the live tests kept meeting the first start, which since 2026-12-01 takes
about a minute (upstream, not LADO: the code of the providers changed only in comments).

Options weighed:

- A (taken, the human's choice): the live tests give OpenCode's config folder the package
  ahead, as the smoke does, through one fixture both use. No wait and no check gets weaker;
  the cost is that no test meets OpenCode's first start in a fresh home any more, the known
  user-visible minute that LAD-347 now holds.
- B: the live tests wait about 3 minutes at the start. The test would take a minute of
  "Waiting for an answer in its terminal" for a pass (a weaker test), and the cell would
  spend 5 more minutes per run.
- C: change the product here (a longer first wait for OpenCode while the package is missing,
  or another status): a change of `providers/` and `runtime.py` during the RC freeze, and the
  tests would still need A or B. The human moved it to its own task, LAD-347.

## What Changes

- `tests/real_clis.py`: the fixture `opencode_plugin_package` moves here from
  `tests/smoke/conftest.py`, unchanged, beside a helper that copies its three parts into an
  OpenCode config folder; both conftests import the fixture, as they import `isolated`.
- `tests/smoke/conftest.py`: uses the shared fixture and helper; behaviour unchanged.
- `tests/live/conftest.py`: `live_provider` gives the test's `<home>/.config/opencode` the
  package for the provider `opencode`, after `own_home`.
- `docs/testing.md`: the live tests' homes get the package too; OpenCode's first start in a
  fresh home is met by no test, LAD-347 holds it.
- `BACKLOG.md`: the entry "The first OpenCode agent on a machine is `blocked` for a minute
  while OpenCode installs its plugin package" leaves, as the tracker task LAD-347 now holds it.
- A requirement in continuous-integration says what the live tests do.
- Patch: tests and docs only, users see nothing, so no CHANGELOG.md line, no API, schema,
  MCP, CLI or UI change.

## Scope

- `tests/real_clis.py`, `tests/smoke/conftest.py`, `tests/live/conftest.py`,
  `docs/testing.md`, `BACKLOG.md`, the continuous-integration spec.

## Out of scope

- What a user sees at OpenCode's first start (about a minute of a blank terminal and
  "Waiting for an answer in its terminal"): the human's decision, task LAD-347.
- Longer waits in the live tests (option B): they would accept the minute as a pass.
- `src/lado/`: nothing changes in the product, `providers/opencode.py` included.
- Kilo: its live cell is green on the same run; nothing changes for it.
- `live.yml`: unchanged; its key reaches only main and tags, so the pull request's live check
  runs here with `make test-live-local PROVIDER=opencode`.

## Acceptance criteria

- AC-1: Every OpenCode live test starts with `<home>/.config/opencode` holding
  `package.json`, `package-lock.json` and `node_modules/@opencode-ai/plugin` of the installed
  OpenCode's version, installed by npm at most once per pytest worker; the homes of the other
  providers' live tests get no such folder.
- AC-2: The smoke and the live tests take the package from one fixture in `tests/real_clis.py`;
  the smoke's behaviour is unchanged (`make test-smoke PROVIDER=opencode` passes).
- AC-3: A failed npm install fails the OpenCode live test with npm's output; it never skips or
  runs without the package.
- AC-4: `make test-live-local PROVIDER=opencode` on the pull request's branch is green (5
  passed, no skip), its report quoted in the build report; no wait or check of
  `tests/live/` is changed.
- AC-5: `make lint`, `make test` and `openspec validate live-opencode-plugin-package --strict`
  pass; `ci-ok` of the pull request is green. After the merge the supervisor runs `live.yml` on
  main and every cell is green.

## Impact

- `tests/real_clis.py`, `tests/smoke/conftest.py`, `tests/live/conftest.py`,
  `docs/testing.md`, `BACKLOG.md`, the continuous-integration spec.
- Users: nothing changes. Version: patch.

## Decisions for the record

- Scale hotfix: a defect with a clear symptom that blocks the RC; review by precision.
- One fixture in `tests/real_clis.py` for the smoke and the live tests, not a copy: "Share,
  don't copy"; `real_clis` is already the helper both layers import (`own_home`, `isolated`).
- The copy lives in a helper beside the fixture, so the two conftests do not repeat the three
  parts' list.
- In `live_provider`, after `own_home`, only for `opencode`: every OpenCode live test goes
  through it, and the folder exists only once `own_home` made `.config`.
- The BACKLOG entry leaves rather than gets a pointer: the tracker task LAD-347 holds the same
  item now (one source of truth; tasks go to the tracker).
- No new unit or integration test: the cause is the real CLI's install time, which only the
  live run meets; AC-4 shows the fix reaches it.

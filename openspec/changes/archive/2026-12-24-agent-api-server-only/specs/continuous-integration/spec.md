## ADDED Requirements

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

## MODIFIED Requirements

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

## REMOVED Requirements

### Requirement: Integration and UI tests run in shards

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "The integration and UI tests run in shards", the same rule with its scenarios named without a mode.

## MODIFIED Requirements

### Requirement: Integration and UI tests run in shards

CI SHALL run the integration tests per Python version (3.10, 3.13) and per Agent API mode
in 6 jobs for `server` and 3 jobs for `inprocess`, each with `-n0` and `--agent-api` of its
mode, and the UI tests in 4 jobs, each with `-n 2`, none of them running `make dist`. A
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

#### Scenario: Both Agent API modes

- **WHEN** CI runs on a pull request
- **THEN** the jobs `integration (<python>, inprocess, <k>)` and
  `integration (<python>, server, <k>)` run for both Pythons, the three shards of
  `inprocess` and the six of `server`, and `ci-ok` fails when any of them fails

#### Scenario: Server mode in six shards

- **WHEN** CI runs the integration tests in `server` mode
- **THEN** each of the jobs `integration (<python>, server, 1)` to
  `integration (<python>, server, 6)` runs `--shard <k>/6`, and each `inprocess` job runs
  `--shard <k>/3`

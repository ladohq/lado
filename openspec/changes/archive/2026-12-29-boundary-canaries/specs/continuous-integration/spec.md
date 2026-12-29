## ADDED Requirements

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

## MODIFIED Requirements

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

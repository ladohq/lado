Task: LAD-377

## Why

Symptom: on a new install of LADO (`uv tool install lado`, LADO's Docker image, any install
from the wheel without `uv.lock`) the LADO server answers every HTTP request with `500
Internal Server Error`, so the web UI does not open. The server's log:

```
TypeError: get_logger() takes 1 positional argument but 3 positional arguments (and 1 keyword-only argument) were given
```

raised in `fastapi/telemetry/_asgi.py`. Every container cell of CI is red on every pull
request since 2026-12-04 (first seen on PR #419), so `ci-ok` is red for all of them.

Cause: `opentelemetry-api` 1.46.0, released on PyPI on 2026-12-04 at 17:20 UTC, changed
`opentelemetry._logs.get_logger`; FastAPI's own telemetry middleware still calls it the old
way. Every FastAPI that LADO allows (`fastapi>=0.142`) depends on `opentelemetry-api>=1.44.0`
with no upper bound and runs that middleware on every request. `uv.lock` pins
`opentelemetry-api` 1.45.0, so the unit, integration and UI tests (`uv sync --locked`) stay
green; the wheel installed without the lock takes 1.46.0. The task first blamed FastAPI
0.165.1 (released 2026-12-03); it is not at fault. Checked by hand, the server of `main`
from a clean environment, `GET /api/health`:

| FastAPI | Starlette | opentelemetry-api | Answer |
|---|---|---|---|
| 0.162.5 (the lock's) | 1.10.0 | 1.46.0 | 500 |
| 0.165.1 | 1.10.0 | 1.46.0 | 500 |
| 0.162.5 | 1.10.0 | 1.45.3 | 200 |
| 0.165.1 | 1.10.0 | 1.45.3 | 200 |

Starlette 1.7.0 to 1.10.0 with `opentelemetry-api` 1.46.0 all give 500: Starlette plays no
part. `main`'s last CI run (2026-12-04 16:28 UTC, before the release) was green.

Options weighed:

- A (taken): an upper bound on the package that broke, `opentelemetry-api>=1.44,<1.46`, as a
  direct dependency of LADO with a comment saying why it is there and when it goes. FastAPI
  keeps no upper bound. Long-term cost: one line about a package LADO does not import itself,
  to be removed once FastAPI or OpenTelemetry restore compatibility; until then LADO does
  not take `opentelemetry-api` 1.46 and later, a package only FastAPI's telemetry uses.
- B: an upper bound on FastAPI (`fastapi<0.165`, the task's first idea). It does not help:
  FastAPI 0.162.5 fails the same way, and every FastAPI from 0.142 on runs the telemetry
  middleware, so no FastAPI that LADO allows avoids it. Rejected.
- C: wait for an upstream fix. New installs stay broken and every pull request's `ci-ok`
  stays red meanwhile. Rejected.

## What Changes

- `pyproject.toml`: a dependency `opentelemetry-api>=1.44,<1.46` with a comment: FastAPI's
  telemetry fails on 1.46.0 (`get_logger` TypeError, every request 500); drop the line once
  a FastAPI or an `opentelemetry-api` release works together again.
- `uv.lock`: made again by `uv lock` for the new direct dependency; `opentelemetry-api`
  stays 1.45.0, nothing else moves.
- `CHANGELOG.md`, `## 0.51.0 (unreleased)`, `### Fixed`: a line that the web UI of a new
  install answers again instead of failing every request.
- `BACKLOG.md`: an entry to remove the bound once upstream works again (P2).
- A patch fix: no API, schema, MCP, CLI or UI change.

## Scope

- `pyproject.toml`, `uv.lock`, `CHANGELOG.md`, `BACKLOG.md`. Nothing in `src/`, `web/`,
  `docker/` or `tests/`.

## Out of scope

- A bound on FastAPI or Starlette: not at fault (option B, the table above).
- A new test: the container cells of CI already install the run's wheel without `uv.lock`
  and caught this on the first pull request after the release; they run on every pull
  request and every push to `main`, inside `ci-ok`. A scheduled install check would only
  find it a few hours sooner.
- Turning FastAPI's telemetry off in LADO's app: it depends on FastAPI's internals, and the
  bound is enough while upstream fixes it.
- `docker/Dockerfile`: it installs the wheel, which carries the bound.
- The patch release after the merge: a release is a task of its own, on the human's word.
- The tracker task's title and description naming FastAPI: corrected in the tracker, not
  here.

## Acceptance criteria

- AC-1: red first: a wheel built from `main` and installed into a clean environment
  without `uv.lock` takes `opentelemetry-api` 1.46.0 or later and its `lado server`
  answers `GET /api/health` with 500; the build report quotes the answer and the versions.
- AC-2: with the bound, the same clean install takes an `opentelemetry-api` below 1.46 and
  `GET /api/health` answers 200 with LADO's version; the build report quotes it.
- AC-3: `uv.lock` agrees with `pyproject.toml` (`uv lock --check`), with
  `opentelemetry-api` still 1.45.0; `make lint` and `make test` pass.
- AC-4: the pull request's container cells and `ci-ok` are green.
- AC-5: by hand, on a clean install from the pull request's wheel, the web UI opens: on
  `lado-check` (Linux) by the lead and on a Mac by the human, by the checklist in the pull
  request.
- AC-6: `CHANGELOG.md` has the line under `### Fixed`; `BACKLOG.md` has the entry to remove
  the bound.

## Impact

- `pyproject.toml`, `uv.lock`, `CHANGELOG.md`, `BACKLOG.md`.
- Users: a new install's web UI works again; installs made before 2026-12-04 17:20 UTC
  never had the broken package.

## Decisions for the record

- Scale hotfix: a defect with a clear symptom and a proven cause; review by precision.
- The bound is on `opentelemetry-api`, the package that broke, not on FastAPI: no FastAPI
  that LADO allows avoids the telemetry call (option B).
- `<1.46` rather than `!=1.46.0`: the break is an API change, so 1.46.x patches are expected
  to keep it; the bound is loosened by hand once a working pair is shown.
- `>=1.44` repeats FastAPI's own floor, so the line does not widen what FastAPI allows.
- The removal is a BACKLOG entry, not a tracker task: a one-line follow-up with no user
  effect; it grows into a task if upstream stays broken.
- No new test: the container cells are the install-without-lock check and run inside
  `ci-ok` (see Out of scope).
- Neutral core: no provider involved.
- Patch, not minor: a fix only.

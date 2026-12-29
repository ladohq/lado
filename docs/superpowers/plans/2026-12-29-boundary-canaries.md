# The CI cell "boundary" with canaries: implementation plan

**Goal:** a required CI job `boundary` runs the fake agent at the tests' container place
with canaries planted where it must not look, and fails on a finding that `KNOWN_GAPS` does
not name, on a named finding no longer found, and on a control value the probe misses; no
value in any output; nothing changes for users.

**Architecture:**
- `tests/integration/fake_agent.py`: the command `probe <since>` (D3, D7).
- `tests/container_place.py`: `launch_fake(..., extra_env=None)` (D5, D12).
- `tests/container/test_agent_in_container.py`: canaries and controls in the box (D4, D5),
  `KNOWN_GAPS` entries with findings (D8, D11), the comparison function, the probe tests,
  marker `boundary` (D2).
- `tests/test_boundary_findings.py` (new): the comparison and the entries' words, no Docker.
- `scripts/smoke_ci.py`: `boundary <out>`; `container` with `container and not boundary`.
- `.github/workflows/ci.yml`: job `boundary`, `ci-ok`'s needs, the container job's marker.
- `Makefile` (`test-boundary`), `pyproject.toml` (marker, deselection), `tests/conftest.py`
  (`OTHER_LAYERS`).
- Docs: `docs/testing.md` (the cell), AGENTS.md (`make test-boundary` in Commands; the
  layer list's container line).

**Tech stack:** Python 3.10+ standard library (`secrets`, `hashlib`, `re`, `os.walk`);
pytest; Docker; LADO's image.

**Spec:** `openspec/changes/boundary-canaries/` (proposal, design.md D1-D12, deltas
`backend-contract`, `continuous-integration`) and
`docs/superpowers/specs/2026-12-29-boundary-canaries-design.md`.

## Global Constraints

- No product file under `src/` changes. No schema, CLI, MCP, UI, API change; no CHANGELOG
  line; no release.
- No canary or control value in any assertion message, log line, `print`, report or file
  the tests write on the host; values travel only by stdin or a file at the place.
- The epic's step numbers and `docs/epics/` appear nowhere in code, docs or specs.
- The longest integration shard does not grow (median of three runs against three of
  `main` the same day, at most +5 %).
- On `lado-check`, Docker is shared: only the run's own image and containers.

## Task 0: Baseline

- [ ] Note three of `main`'s CI runs of the day: the longest integration shard and each
  container cell's time. Record the run ids in the build report.

## Task 1: The comparison, unit first

**Files:** `tests/container/test_agent_in_container.py` (the function and the entries),
`tests/test_boundary_findings.py` (new).

- [ ] Write the failing unit tests: `test_unexplained_finding_fails`,
  `test_listed_finding_not_found_fails`, `test_missing_control_fails`,
  `test_process_places_match_without_path`, `test_message_names_place_not_value` (a real
  canary value in the input, absent from the message), `test_entries_name_no_step`,
  `test_shipped_backend_entries_say_so`. The unit test imports the module's pure part
  without Docker (move the function and `KNOWN_GAPS` into a module both import, e.g.
  `tests/container/boundary.py`, if importing the test module drags Docker in).
- [ ] `KNOWN_GAPS[name] = (missing, ends, findings)`; `gap()` and
  `test_every_gap_has_its_test` follow; the words of `skill_links`, `workspace_at`,
  `server_restart` (D11).
- [ ] `compare(found, planted, gaps) -> list[str]`: the problems, each `<kind> in
  <where>[ at <path>]`, named by kind, never by value.
- [ ] `make test` green.

## Task 2: The probe

**Files:** `tests/integration/fake_agent.py`.

- [ ] `probe <since>`: the four places of D7, pattern `ladocanary[0-9a-f]{32}`, `sha256` of
  each match, files by change time `>= since - 60`, its own `logs/` and `/proc`, `/sys`,
  `/dev` left out, paths with `<canary>`; `report(probe={"found": [...], "files": n})`.
  Document it in the module's docstring among the commands.
- [ ] Unit check of the pattern not matching the module's own source (a line in
  `tests/test_boundary_findings.py`: `test_probe_source_holds_no_canary`).

## Task 3: Canaries and controls in the box

**Files:** `tests/container_place.py`, `tests/container/test_agent_in_container.py`.

- [ ] `launch_fake(..., extra_env=None)` merged into the launch environment; the launch
  order's guard (`tests/test_container_place.py`) still green.
- [ ] The box: values made first; `LADO_TMUX_SOCKET=lado-test-<tmux canary>`; the
  `lado_home` file; projects `p-other` (secret on stdin, session started locally through
  `lado start` with the fake provider, idle) and `p-idle`; the controls in `extra_env`, in
  a file `controls` at the place and on a `sleep`'s command line in the container (the
  script on stdin). Everything cleaned in the fixture's `finally` (the other session
  stopped).
- [ ] Tests (marker `boundary` on the module beside `container`): `test_canaries_planted`,
  `test_probe_finds_every_control`, `test_probe_leaves_its_own_record_out`,
  `test_findings_are_the_known_ones` (types `probe <since>`, waits for `seen.json`'s
  `probe`, runs `compare`, asserts no problem). Run here only where Docker runs; on
  `lado-check` by `make docker test-boundary`. On the first green run, write the measured
  findings of `lado_variables` into its entry (D8 names the expected set).

## Task 4: The marker, the command, the job

**Files:** `pyproject.toml`, `tests/conftest.py`, `Makefile`, `scripts/smoke_ci.py`,
`.github/workflows/ci.yml`, `tests/test_ci_workflow.py`, `tests/test_smoke_ci.py`.

- [ ] Marker `boundary` registered and deselected by default; `OTHER_LAYERS` names it.
- [ ] `make test-boundary`: `uv run pytest -m boundary -n0 -v`.
- [ ] `smoke_ci.py boundary <out>`; `container` runs `container and not boundary`. Tests:
  `test_boundary_runs_the_marker_with_the_pass_rule`, the container's expression.
- [ ] Job `boundary` (`ubuntu-24.04`, `timeout-minutes: 30`, checkout, uv, node,
  `uv sync --locked`, `make docker`, `docker version`, `smoke_ci.py boundary
  "$RUNNER_TEMP/boundary"`, its out uploaded `if: always()`); `ci-ok`'s needs. Tests:
  `test_boundary_job_builds_then_tests_on_amd64`, `test_boundary_job_runs_on_every_run`,
  `test_boundary_job_prints_docker_version`, `test_container_job_leaves_the_boundary_tests_out`.
- [ ] `make lint`, `make test` green.

## Task 5: Docs

- [ ] `docs/testing.md`, under "The container backend and the backend contract": the cell
  (what it plants, what the probe searches, the controls), how to read its failure (`<kind>
  in <where> at <path>` and what to do: fix the leak, or add the finding to the entry whose
  gap explains it, with the reason), how an entry leaves the list (the change that closes a
  gap removes the entry, its test and its findings), the launch order's guard, the Mac's
  one command, and that no value is ever printed. The CI section: the job `boundary`.
- [ ] AGENTS.md: `make test-boundary` in Commands; the container layer's line names the
  cell. Keep it under 200 lines (`tests/test_agents_md.py`).

## Task 6: CI and the demonstration

- [ ] Push; the job `boundary` green, the container job green; record its time and the
  container cells' times.
- [ ] Red once (D10): a commit copying the `lado_home` canary into the agent's folder at the
  place; `boundary` red naming "lado_home in files at .../boundary-canary"; the log
  searched for the value (none); the run's link in the pull request; revert.
- [ ] Three CI runs of the pull request against three of `main` the same day: the longest
  integration shard's median within +5 %; the job's own time; if `boundary` is the slowest
  job of `ci-ok`, say so with numbers.

## Task 7: Manual check

- [ ] The checklist in the pull request (the standing traps of the brief): Linux on
  `lado-check` first, then the human's Mac; `make docker test-boundary` green; the red-once
  reproduced by hand; `docker version` in the report; `docker images` before and after on
  `lado-check`; reports as Markdown in `${TMPDIR:-/tmp}/lad-444-report-<time>.md`.

## Regression

`make lint`; `make test`; CI's integration, UI, container and boundary jobs green;
`openspec validate boundary-canaries --strict`; the trial archive in a copy.

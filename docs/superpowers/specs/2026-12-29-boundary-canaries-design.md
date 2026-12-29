# The CI cell "boundary" with canaries: design

Task: LAD-444. Change: `openspec/changes/boundary-canaries/`.

## What the user sees

Nothing. LADO, its sessions, the UI, the CLI and Docker behave as before. What changes is
in CI: a new required check `boundary` runs the fake agent in a container of LADO's image
and fails when the agent can see something it must never see (a file of LADO's home
folder, another session's or another project's secret, LADO's tmux socket) that is not on
the list of known gaps. The list starts with the gaps found when the container place was
built; each later change that closes one removes it, and a new leak turns CI red.

Out: closing any gap; a container backend users can choose; real agent CLIs in the
container; the job on arm64 (the human's Mac run covers it by hand); a summary of the
findings on GitHub's run page; any schema change, CHANGELOG line or release.

## Root cause

The container tests check what the agent at the second place *lacks*, never what it
*sees*. A leak shows only when a value planted where an agent must not look is searched for
in everything the agent can reach, and the search fails CI on a find nobody listed.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | Canaries around the module's box, the fake agent's `probe` by the canaries' shape, findings compared with `KNOWN_GAPS` extended by the findings each entry explains; the agent-in-container module moves to a new required job `boundary` | ~250-350 test lines; one more amd64 job of ~5-6 minutes per CI run; each later step removes an entry |
| B | The same probe inside the job `container` | No second image build, but the boundary is no check of its own: its red hides among the image's tests in four cells, and the epic's gate names a cell that does not exist |
| C | The test greps the container with `docker exec`, no agent step | Sees what `docker exec` sees, not what the agent's process reaches; needs the values in the test's command lines |

A against ROADMAP.md: the next stages put an agent in an OS user or a container of its own;
the cell is the check that each of them reaches nothing of LADO's, and its list is the work
left. Against AGENTS.md: neutral core (the fake agent stands for every provider; real CLIs'
bundles are later steps, and the cell then runs what they render); one source of truth
(the known findings are part of `KNOWN_GAPS`' entries, no second list); no silent drops (a
finding unlisted fails, a listed one not found fails, a control not found fails); only what
is used (no switch for the red-once demonstration, no job summary nothing reads).

## The design

The decisions D1-D12 are in the change's `design.md`. In short:

- **Canaries** (D3, D4): `ladocanary` + 32 hex digits, one per run and kind, made in the
  test: a file in the agent's folder under the host's `LADO_HOME`; a secret of project
  `p-other` whose session runs on the host with a fake agent; a secret of project `p-idle`
  with no session; LADO's tmux socket named `lado-test-<canary>`.
- **Controls** (D5): a second value per kind where the agent sees it (its environment, a
  file of its folder, a process's command line at the place), found every run in each of
  four places, or the probe is broken.
- **The probe** (D7): the fake agent's `probe <since>` searches its environment, `ps` and
  `/proc/*/cmdline`, `/proc/*/environ` and the files changed since the run began (its own
  logs left out) for the shape, and writes `{hash, where, path}` to `seen.json`; a path
  with `<canary>` in place of a match; never a value (D9).
- **The list** (D8): `KNOWN_GAPS[name] = (missing, ends, findings)`; expected today:
  `lado_variables` explains the tmux socket's canary in the agent's environment, the process
  environments and the agent's config `fake.json` at the place (measured; the design's
  `env.json` is gone once the agent started). A pure comparison function, unit-tested.
- **CI** (D1, D2, D6): job `boundary` on `ubuntu-24.04`, `make docker`, `docker version`,
  `scripts/smoke_ci.py boundary`; `ci-ok` needs it; job `container` runs
  `container and not boundary`. Here: `make test-boundary`; on the Mac `make docker
  test-boundary`.
- **The entries' words** (D11) and the launch order's guard named in `docs/testing.md` (D12).

## Tests per requirement

| Requirement | Test | Layer |
|---|---|---|
| Canaries are planted where the agent must not look | `test_agent_in_container.py::test_canaries_planted` (each kind in its place on the host; the other session running; values differ from a second `make_canaries()`) | boundary (container) |
| A control value of each kind is where the agent can see it | `::test_probe_finds_every_control` (each control in each of the four places) | boundary |
| The fake agent probes what it can reach | `::test_probe_finds_every_control`; `::test_probe_leaves_its_own_record_out` (no file finding under the agent's `logs/`) | boundary |
| The known findings are the gaps' entries | `::test_findings_are_the_known_ones`; `tests/test_boundary_findings.py::test_unexplained_finding_fails`, `::test_listed_finding_not_found_fails`, `::test_missing_control_fails`, `::test_process_places_match_without_path` | boundary; unit |
| A canary's value never leaves the test | `tests/test_boundary_findings.py::test_message_names_place_not_value`; the red-once run's log searched for the value by the developer | unit; CI by hand |
| Each gap says what ends it | `tests/test_boundary_findings.py::test_entries_name_no_step` (no `S<digit>`, no `docs/epics`), `::test_shipped_backend_entries_say_so` | unit |
| CI runs the boundary cell on every run | `tests/test_ci_workflow.py::test_boundary_job_builds_then_tests_on_amd64`, `::test_boundary_job_runs_on_every_run`, `::test_boundary_job_prints_docker_version`; `ci_ok_needs_every_other_job` (exists); `tests/test_smoke_ci.py::test_boundary_runs_the_marker_with_the_pass_rule` | unit |
| CI builds and smoke-tests LADO's image (modified) | `tests/test_ci_workflow.py::test_container_job_leaves_the_boundary_tests_out`; `tests/test_smoke_ci.py` for `container`'s marker expression | unit |

End to end: the job `boundary` green on the pull request, and red once (D10) with its link.
Regression: `make lint`, `make test`, the integration suite in CI (the fake agent serves
every integration test; `probe` is a new command and changes no other), the container job
green in CI and no slower,
`openspec validate boundary-canaries --strict` and the trial archive.

## Manual check

Linux on `lado-check` first (Docker 27.0.3, shared daemon: only the run's own image and
containers, `docker images` compared before and after, no prune), then the human's Mac
(Docker Desktop 4.102, engine 29.10.1, arm64): the branch in a fresh clone, `make docker
test-boundary` green; the red-once demonstration reproduced by hand (the `lado_home`
canary also copied into the container) and red naming only kind and place; the value
searched for in the log and not found. The product does not change, so no normal LADO
session is needed. The pull request carries the checklist with the standing traps.

## 0. Baseline

- [x] 0.1 `main`'s three CI runs of the day: the longest integration shard each and the
  container cells' times. Check: run ids and numbers in the build report.

## 1. The comparison and the entries (D8, D9, D11)

- [x] 1.1 `KNOWN_GAPS` entries `(missing, ends, findings)`; `skill_links`, `workspace_at`,
  `server_restart` worded as D11. Check: `tests/test_boundary_findings.py::
  test_entries_name_no_step`, `::test_shipped_backend_entries_say_so`;
  `test_every_gap_has_its_test` still green.
- [x] 1.2 The pure `compare` and its messages. Check: `tests/test_boundary_findings.py::
  test_unexplained_finding_fails`, `::test_listed_finding_not_found_fails`,
  `::test_missing_control_fails`, `::test_process_places_match_without_path`,
  `::test_message_names_place_not_value`; `make test`.

## 2. The probe (D3, D7)

- [x] 2.1 `fake_agent.py`'s `probe <since>` and its docstring line. Check:
  `tests/test_boundary_findings.py::test_probe_source_holds_no_canary`; task 3.3.

## 3. Canaries and controls (D4, D5, D12)

- [x] 3.1 `launch_fake(..., extra_env=None)`. Check: `tests/test_container_place.py`
  green (the launch order's guard).
- [x] 3.2 The box plants the canaries (the other session running locally) and the
  controls; cleans up. Check: `test_agent_in_container.py::test_canaries_planted`.
- [x] 3.3 The probe tests, marker `boundary`. Check: `::test_probe_finds_every_control`,
  `::test_probe_leaves_its_own_record_out`, `::test_findings_are_the_known_ones` green by
  `make docker test-boundary` on `lado-check`; the measured findings of
  `lado_variables` in its entry.

## 4. Marker, command, job (D1, D2, D6)

- [x] 4.1 Marker `boundary` (`pyproject.toml`, `tests/conftest.py`), `make test-boundary`.
  Check: `make test` collects none of the module.
- [x] 4.2 `smoke_ci.py boundary`; `container` without the boundary's tests. Check:
  `tests/test_smoke_ci.py::test_boundary_runs_the_marker_with_the_pass_rule` and the
  container's expression.
- [x] 4.3 Job `boundary` and `ci-ok`'s needs. Check: `tests/test_ci_workflow.py::
  test_boundary_job_builds_then_tests_on_amd64`, `::test_boundary_job_runs_on_every_run`,
  `::test_boundary_job_prints_docker_version`,
  `::test_container_job_leaves_the_boundary_tests_out`,
  `::test_ci_ok_needs_every_other_job_and_runs_whatever_their_results`.

## 5. Docs

- [x] 5.1 `docs/testing.md` (the cell, reading its failure, an entry leaving the list, the
  launch order's guard, the Mac's command) and AGENTS.md (`make test-boundary`). Check:
  `tests/test_agents_md.py`; no step number or `docs/epics` link (grep).

## 6. CI and the demonstration (D10)

- [x] 6.1 `boundary` and `container` green on the pull request; times recorded.
- [x] 6.2 Red once: the `lado_home` canary copied into the place, `boundary` red naming
  kind and place only, the log free of the value, the link in the pull request, reverted.
- [x] 6.3 Three runs against three of `main` the same day: the longest integration shard
  within +5 %; the job's own time; said if it is the slowest of `ci-ok`.

## 7. Manual check

- [ ] 7.1 The checklist in the pull request; Linux (`lado-check`) then the Mac:
  `make docker test-boundary` green, red-once by hand, reports with `docker version`.
  Linux done (green, red once, Docker 27.0.3); the Mac's run is the human's, after the
  review.

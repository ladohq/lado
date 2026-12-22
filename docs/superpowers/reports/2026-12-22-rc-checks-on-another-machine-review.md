# LAD-433 rc-checks-on-another-machine: review report

Pull request #485 `hotfix/lad-433-rc-agent-checks` → `main`. Scale: hotfix.
Head reviewed: `7dae7030`. Documents only: docs/release.md gets section 4.8 (checks of an
RC by a coding agent on another machine), carried from #432 by cherry-pick with its author
kept (`49ad8cf4` → `3db4a24e`, `a2291375` → `a3519023`) and revised to the current
docs/release.md and 0.52.0's server mode; 4.6's `.env` gets `LADO_GIT_NAME` and
`LADO_GIT_EMAIL`. `docs/releases/0.52.0.md` names the session loop's process as `ps`
shows it, `… lado.cli loop <session>`, in five places (#433's finding). #432 and #433 are
closed with comments linking #485.

## Rounds

1. Local, precision, over `238c7e16..7dae7030`, against the change's proposal and tasks;
   then external round 1 (Claude Code GitHub Action), which read both documents.

External rounds used: 1 of 1. Result: converged; no blocker, no important finding; CI
`ci-ok` green on `7dae7030` after one rerun of a failed job.

## Findings

- R1 (local, minor, declined): proposal.md quotes 4.8 with "no `docker system prune`",
  while the shipped 4.8 says "no Docker command that removes containers, images, volumes
  or networks it did not make" (`ad56e683`, required by `tests/test_docker.py`). The
  deviation and its reason are in the build report, the PR description and #432's closing
  comment.
- R2 (local, minor, declined): the PR description garbles the commit mapping and describes
  closing #432/#433 as future; wording only, the diff is described correctly.
- R3 (external, refuted): 4.8's "4.4's user's way back" matches 4.4's own wording.

## Checks

Developer: `make test` 7605 passed, 14 skipped; the release-document tests and
`make lint` green; `openspec validate rc-checks-on-another-machine --strict` valid; trial
archive 103/103. PR CI run 51016738061: `integration (3.13, inprocess, 3)` failed once on
`tests/integration/test_mcp_tool_calls.py::test_no_tmux_is_told_as_its_reason`, passed on
rerun (flake, LAD-409 recurred). Smoke skipped (docs-only, within ci.yml's skip list).

## Residual risk

- 4.8 is a procedure for an agent never run end to end; 0.52.0rc1 is its first real use.
- Live tests not needed: no change under `providers/`, `hooks.py`, `mcp_server.py`,
  `runtime.py`, `agent_env.py` or `tests/live/`.

## Found on the way

The flaky test above (LAD-409 recurred), left to the supervisor.

# LAD-325 artifact-files-own-folders: review report

Pull request #373 `fix/lad-325-artifact-files-own-folders` → `main`. Scale: tweak, review
precision. Head reviewed: `b0a380f7`. `artifacts.write` resolves the agent's path (links
included) and takes the file only from the agent's own folders: the folder LADO started
it in, its worktree (a run's shared worktree for each of its workers) and its temporary
folder; LADO's folder is never a source. Anything else is refused with the rule; the
`write_artifact` tool description and the kits guide state the same rule.

## Rounds

1. Local, precision, `origin/main...b0a380f7` (accuracy and a check against the spec
   `artifact-files`): every requirement and scenario has code and a test, `tasks.md`
   checked whole, decisions D1-D9 kept, nothing out of scope. No finding.

External 1, Claude Code GitHub Action (request 17:31:21Z, "Claude finished" 17:32:24Z):
read the risky code whole (`artifacts.py`, `mcp_server.py`, `providers/base.py`, the
tests); docs and openspec were read locally only. E1, E2, E4 confirmed minor and
declined, E3 refuted.

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| E1 | A hard link to `lado.db` inside the agent's folder passes the check | minor | declined: the class "the agent copies the file itself", already named in docs/design/artifacts.md and the proposal's Out of scope |
| E2 | The agent can rewrite its `temp-dir` record in `LADO_HOME/agent-state/` to a folder of its own | minor | declined: needs writes to `LADO_HOME` as the same user, class D6; closed by a separate user for agents |
| E3 | A relative `cwd` would resolve against `lado mcp`'s working folder | — | refuted: `cwd` is always absolute (`git rev-parse --show-toplevel`, or the run's worktree) |
| E4 | No test of a temporary folder inside `LADO_HOME`; the refusal's hint would then name it | minor | declined: an unreal setup, and the refusal is still right by D3 |

Checked by hand, no defect: a symlinked `cwd` (`/var/folders` on macOS), a link
`latest.md` → `shot-1.png` (the type follows the resolved name), `artifacts.write` called
only from `mcp_server.py`, `is_relative_to` available on Python 3.10+.

Metrics: 1 local round, 1 external, 0 substitute; 0 local findings; 3 external confirmed
(all minor, all declined), 1 refuted; 0 findings in code changed by the developer's
clean-up.

## Checks at `b0a380f7`

- `make lint`: clean
- Unit tests `tests/test_artifacts.py`, `test_temp_dirs.py`, `test_mcp_server.py`,
  `test_runtime_start_approved.py` (`-n auto`): 183 passed
- `uv run pytest -m integration -n0` on the new refusal test and the worktree-file test of
  `tests/integration/test_agents.py`: 2 passed
- Red first, repeated by the reviewer: with `artifacts.py` from main, six refusal tests
  (eight cases) fail with "DID NOT RAISE", nine positive tests pass
- `openspec validate artifact-files-own-folders --strict`: valid
- Live run `make test-live-local`, all four CLIs: green at `17b51def` (later commits
  change tests and `tasks.md` only); no separate live test of the refusal (D7)
- CI: `ci-ok` pass, `mergeStateStatus` CLEAN

## Not checked, residual risk

- Full `make test-integration` and `make test-ui` locally (CI ran them).
- macOS locally.
- The human's manual check by the pull request's checklist.
- Codex in a sandbox with another `TMPDIR`: seen by the live run only.
- Flake on the way: `test_github_login_takeover::test_an_outside_token_is_taken_over_once_and_then_not_used`
  (integration 3.10, shard 2, at `ac1789b6`, a timeout), proposed to the human as a task.

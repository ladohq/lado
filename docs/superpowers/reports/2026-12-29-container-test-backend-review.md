# LAD-443 container-test-backend: review report

Pull request #500 `feature/lad-443-container-test-backend` → `main`. Scale: full.
Head reviewed: `870e337f`. A test-only second backend: the fake agent runs in a container
of LADO's image, with neither LADO's home, its tmux nor its files, and still reaches the
server (hooks, MCP tools, delivered messages) over TCP with its token. One contract
(`tests/backend_contract.py`) runs the same cases on the local and the container backend;
what the container still lacks is listed as strict expected failures named in words.
Nothing changes for users: `lado server` opens no TCP listener by itself, the schema stays.

## Rounds

1. Local, breadth, over `4a1fbe4a..56c7f596`; external 1 and 2 (Claude Code GitHub
   Action): E1–E4, X1–X11, F1–F3.
2. Local, precision, over `56c7f596..86d88c34`: converged.
3. Manual check: Linux (Docker 27.0.3) passed; the Mac (Docker 29.10.1) found M1, and the
   pull request returned from the merge gate.
4. Local, precision, over `86d88c34..870e337f`: converged. No external round: the cap of
   2 was spent.
5. The Mac's step 1 rerun on `870e337f`: passed.

Result: converged; CI on `870e337f` green (run 52489186398, 33 checks), PR CLEAN.

## Findings

- M1 (manual check on the Mac, important, fixed in `870e337f`): the test backend told a
  missing container by Docker's text, case-sensitively; Docker 29 writes
  `no such object` in lower case, so `alive()` raised instead of returning false (2 failed
  on the Mac). Docker's and tmux's words are now matched without case; a unit test covers
  Docker 27's and 29's wording and was seen red on the old code; the Mac rerun gave 23
  passed, 9 xfailed.
- F3 (external, important, fixed in `86d88c34`): `ContainerGitWorkspace` refused
  `exclude_worktrees`/`include_worktrees`, which a worker's and a run's start need, and
  the refusal was not listed; now three contract cases on both backends, and
  `workspace_at` listed as a strict xfail.
- F1 (local and external, minor, fixed in `86d88c34`): the gap tests'
  `xfail(raises=AssertionError)` took a fixture failure for a gap.
- E3, X2, X1 (external, minor, fixed in `86d88c34`): a too narrow annotation of `_stop`;
  `same()` resolving a foreign place's path; a tautological `terminal_size` check.
- D1 (local, minor, declined this round): two stale lines in the PR description about the
  manual check, and two checklist fixes (`/tmp/` on macOS, pytest's kept folders); text
  only.
- F2, X3–X7, X9, X11, E1 (minor, declined with reasons): a contract case for
  `rev_parse_path`; the place refusal checked on two verbs (one shared guard); viewer
  labels proven elsewhere; indirect signs in gap tests; the server restart test last by
  file order (`-n0`, order kept); the token test a snapshot (the token only in a 0600
  file through stdin); a broken registry JSON written only by tests; `lsof` missing off
  macOS; a bad port in `_tcp_address` set only by tests.
- E2, E4, X8, X10 (external, refuted).

## Checks

Reviewer on `870e337f`: `make lint` green, `tests/test_container_place.py` 7 passed, the
M1 test red on the old code. Developer: `make test` 7768 passed. CI green, the container
tests on amd64 and arm64. `openspec validate --specs --strict` green after the archive.

Manual checks:
- Linux (`lado-check`, Kilo): 23 passed, 9 xfailed; a normal session; launch −0.3 %
  against `main`.
- Mac (Docker Desktop, Docker 29.10.1): a normal session, launch +0.5 %; the rerun on
  `870e337f` 23 passed, 9 xfailed, no container left.

## Not checked (residual risk)

- CI's Docker is older than 29.x: a future change of Docker's wording is caught only by
  the unit test of the known wordings.
- The leftover-process check of pytest does not work on macOS 27 (a warning, not this
  change's).
- The reviewer ran no container test (no Docker); the evidence is CI and the two manual
  runs.
- Task 7.3 of `tasks.md` stayed unchecked with its "open" line; the manual check it names
  passed on both machines (above).

# LAD-400 session-passes-keep-connection: review report

Pull request #454 `hotfix/lad-400-idle-server-cpu` → `main`. Scale: hotfix, review depth
precision, widened for `state.py` as the design asks. Head reviewed: `7de4daf8`. A
session's passes (`loop.passes`, in `lado server`'s keeper thread and in `lado loop`) and
the keeper's look keep one `lado.db` connection for their run instead of opening one per
`state` call; no transaction or read snapshot is left between calls, a replaced or deleted
`lado.db` is reopened, another schema still ends the passes.

## Rounds

1. Local, precision over `0892663e..7de4daf8` (spec, tests, silent failures, comments and
   docs, general and architecture against AGENTS.md; types skipped: no new public types
   besides the private `_Kept`): F1.

External round 1 (Claude Code GitHub Action) on the same range: read `state.py` (the
connect, transaction and kept regions and the fetch sites) and the `loop.py` and
`server/run.py` diffs; not the tests, `container_helpers.py`, the docs or openspec, which
were reviewed locally. No blocker; F1 agreed, F2-F4.

External rounds used: 1 of 1 (hotfix cap). Result: converged.

## Findings

- Confirmed, fixed: none.
- Refuted: F3 (an exception from `Keeper.look()` ends `run` and skips the `KEEP_JOIN`
  wait: unchanged from main), F4 (on a fresh home the first kept call reopens once:
  intended and commented at `connect()`).
- Declined, both minor:
  - F1: under `kept_connection`, a `connect()` nested inside another `connect()` block
    outside `transaction()` gets the same connection, and the inner block's release rolls
    back an outer manual `BEGIN IMMEDIATE`. Not reachable today: no such nesting in
    `state.py`, no `state.connect()` outside it, and the callbacks run inside a
    transaction on the pass path make no `state` call. Latent; left to the human (a
    BACKLOG entry if wanted).
  - F2: the release checks only `in_transaction`, so an unfinished SELECT in autocommit
    would keep a read snapshot unseen. The invariant is in `kept_connection`'s docstring,
    and `test_no_read_snapshot_is_left_between_calls` shows the checkpoint not busy after
    the pass path's calls.

## Checks

- `make lint`: clean. `uv run pytest -n auto tests/test_state_kept.py tests/test_loop.py
  tests/test_server_run.py tests/test_state.py`: 299 passed.
- Mutation, `state.kept_connection` replaced by a null context: the passes test failed
  `assert 160 <= 1`, the keeper test `assert 5 == 1`.
- `openspec validate session-passes-keep-connection --strict` and the trial archive green;
  after the archive `openspec validate --specs --strict`: 100 passed.
- CI on `7de4daf8`: `ci-ok` green. The developer reports `make test` 7429 passed and the
  integration suites 387 (default) and 469 (`server`) passed.
- CPU at rest in LADO's container: the developer's figures, not re-measured by the
  reviewer.
- Manual checklist: the developer in LADO's container passed; `lado-check` (Kilo,
  OpenCode) and the human on macOS (Claude Code) were still ahead at the merge (task 4.5).

## Residual risk

- Not run locally: the full unit, integration and container suites (CI ran them green).
- The container test helpers read a copy of `lado.db` with its `-wal`: checked by reading
  only, CI green.
- Out of scope by design: the server's CPU with no session, a kept connection for the
  Agent API's and the UI's requests.
- Found on the way: none new.

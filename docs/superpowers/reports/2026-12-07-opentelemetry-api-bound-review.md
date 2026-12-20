# LAD-377 opentelemetry-api-bound: review report

Pull request #421 `hotfix/lad-377-opentelemetry-api-bound` → `main`. Scale: hotfix, review
by precision. Head reviewed: `6b91bde7`. A new install's server answered every request with
500 because `opentelemetry-api` 1.46.0 changed `get_logger` and FastAPI's telemetry calls it
the old way; LADO now depends on `opentelemetry-api>=1.44,<1.46` directly.

## Rounds

1. Local, precision, `origin/main...6b91bde7`: the whole diff (`pyproject.toml`, `uv.lock`,
   `CHANGELOG.md`, `BACKLOG.md`, the change's files) against the spec, `tasks.md` (9 of 9
   checked), and the cause reproduced on its own: a clean environment with FastAPI 0.165.1
   answers 500 with `opentelemetry-api` 1.46.0 and 200 with 1.45.3. Finding F1.
2. External 1, Claude Code GitHub Action (request 20:13:52Z, finished 20:14:41Z): no
   blockers, confirmed F1. It read the diffs of `pyproject.toml`, `uv.lock`, `CHANGELOG.md`
   and `BACKLOG.md`; the openspec files were read only by the local round.

External rounds used: 1 of 1. Result: converged.

## Findings

- Declined: F1 (minor): the CHANGELOG line says "An install made after 2026-12-04", while
  installs on 2026-12-04 after 17:20 UTC broke too ("since" is more exact); the meaning for
  the user does not change. The human kept it as it is.

## Checks

- `make lint`: green. `uv lock --check`: passes, `opentelemetry-api` in the lock stays
  1.45.0. `openspec validate opentelemetry-api-bound --strict`: valid; `openspec validate
  --specs --strict`: 99 passed.
- `make test` (build report): 6915 passed, 14 skipped.
- CI on `6b91bde7`: 33 of 33 jobs green, `ci-ok` green, container 4 of 4; no reruns.
- Manual check (AC-5): passed on Linux (`lado-check`, the lead: `main` gives 500, the
  branch's wheel takes 1.45.3, `/api/health` ok, the UI answers 200) and on a Mac (the
  human, 2026-12-07: all six steps of the checklist, the UI opens with a clean console).

## Not checked / residual risk

- The bound `<1.46` also keeps out later 1.46.x and 1.47 even once upstream works again; it
  is loosened by hand, by the P2 entry in BACKLOG.md.
- No change to `providers/`, `hooks.py`, `mcp_server.py`, `runtime.py`, `agent_env.py` or
  `tests/live/`: live tests not needed.

## Found on the way

None.

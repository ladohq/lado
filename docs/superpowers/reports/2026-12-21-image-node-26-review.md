# LAD-417 image-node-26: review report

Pull request #481 `fix/lad-417-image-node-26` → `main`. Scale: tweak. Head reviewed:
`aa383058`. LADO's image copies Node and npm from `node:26-bookworm-slim` pinned by digest
instead of `node:22`; the Dockerfile's `node` stage is the one source of the image's Node
major: the container tests read it from there, and a unit test fails, naming the file and
line, when a text that names the image's Node (the agents' container note, `docker/`,
`docs/install.md`'s Docker part, `docs/design/modules.md`, `docs/testing.md`) names
another major. CHANGELOG tells Docker users of the move and of rebuilding native modules.

## Rounds

1. Local, precision, over `0149da4b..aa383058`, checked against the spec. External round 1
   (Claude Code GitHub Action, read every non-openspec file of the diff; the openspec files
   checked locally): no blockers.

External rounds used: 1 of 1. Result: converged; CI on `aa383058` green.

## Findings

- Confirmed: R1-F1 (minor), declined: `docs/install.md` says "0.52.0 moved to Node 26"
  inside the guarded `## Docker` section, so the next major move will have the guard ask
  to reword a historical line. The failure is loud and names the line; the rewording
  belongs to that move.
- Refuted: R1-F2: the guard does not catch a deleted mention of Node. The spec asks that
  every text that names the image's Node names the stage's major, not that the mention
  exists.

## Checks

`make lint` green; `make test` 7532 passed (developer); `tests/test_docker.py` 80 passed;
the guard probe (an in-memory swap of 26 to 22 over the guarded texts) named 11 lines in
all 7 texts; `openspec validate image-node-26 --strict` and `openspec validate --specs
--strict` green. PR CI: 39 checks pass, `ci-ok` green, container cells on amd64 and arm64
and the smoke of every provider on Linux and macOS green.

## Residual risk

- `make docker` and `make test-container` not run locally (no Docker); CI's container
  cells stand for them.
- Live tests not run: `src/lado/runtime.py` changed only in the container note's text.

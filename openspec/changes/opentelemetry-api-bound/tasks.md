## 1. Red first

- [x] 1.1 Before the fix, from `main`'s `pyproject.toml`: build the wheel (`uv build --wheel
  -o "$TMPDIR/red"`), install it into a fresh environment without `uv.lock`
  (`uv venv "$TMPDIR/red/venv"` and `uv pip install --python "$TMPDIR/red/venv" "$TMPDIR"/red/*.whl`),
  start `lado server --port 0` from it with its own `LADO_HOME` and `LADO_TMUX_SOCKET`, and
  `curl` its `/api/health`: 500 with `get_logger` in the server's log. Quote the answer and
  the installed versions of `fastapi`, `starlette` and `opentelemetry-api` in the build
  report (AC-1). Stop the server; nothing is committed.

## 2. The bound

- [x] 2.1 `pyproject.toml`: add `"opentelemetry-api>=1.44,<1.46",` to `dependencies` in its
  alphabetical place, with a comment above it: FastAPI's telemetry fails on 1.46.0 (every
  request 500, `get_logger` TypeError), drop the line once a FastAPI or `opentelemetry-api`
  release works together again (LAD-377).
- [x] 2.2 `uv lock`, then check that `opentelemetry-api` is still 1.45.0 and that no other
  package's version moved (`git diff uv.lock`); `uv lock --check` passes (AC-3).
- [x] 2.3 Repeat 1.1 with the change: the clean install takes an `opentelemetry-api` below
  1.46 and `/api/health` answers 200 with LADO's version; quote it (AC-2).

## 3. Records

- [x] 3.1 `CHANGELOG.md`, `## 0.51.0 (unreleased)`, `### Fixed`: a bold title and at most
  three lines in the user's words, e.g. **The web UI of a new install opens again.** An
  install made after 2026-12-04 answered every request with "Internal Server Error": a new
  release of a library FastAPI uses broke it; LADO now keeps the version that works (AC-6).
- [x] 3.2 `BACKLOG.md`, tier P2: an entry to remove the bound once a FastAPI or
  `opentelemetry-api` release works together again (with `Size:`, `Why here:`, `Found:`
  lines), in a commit of its own (AC-6).

## 4. Checks

- [x] 4.1 `make lint` and `make test` pass (AC-3).
- [x] 4.2 `openspec validate opentelemetry-api-bound --strict` passes, and the trial archive
  with `--skip-specs`.
- [ ] 4.3 The pull request from `hotfix/lad-377-opentelemetry-api-bound` to `main` explains
  the cause and carries the manual checklist (AC-5): a clean install from the pull request's
  wheel (`uv tool install` of the wheel, own `LADO_HOME` and `LADO_TMUX_SOCKET`, never the
  socket `lado` or `~/.lado`), `lado ui` or `lado server`, the web UI opens; in zsh write
  `${var}` before a colon. Its container cells and `ci-ok` are green (AC-4).

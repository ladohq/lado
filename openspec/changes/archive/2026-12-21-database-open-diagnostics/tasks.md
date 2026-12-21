## 1. Red first

- [x] 1.1 The unit tests of design D6 in `tests/test_state.py` (and the `is_locked` check):
  garbage `lado.db`, a held lock with a short `WAL_RETRY`, the Python 3.10 line, a failing
  holder reader, no holder read on success. Check: red on `main`'s code (no `__notes__`);
  command and output in the build report.

## 2. The notes

- [x] 2.1 `state.py`: `WAL_RETRY = 10` replaces the literal of `_open`'s retry (design D4);
  the step around each statement of `_open` and `_opened`; on `sqlite3.Error` the notes of
  D2 are added and the exception re-raised unchanged (D1); the holder reader of D3; the
  docstrings say so. Check: 1.1 green; `tests/test_state.py`, `tests/test_state_kept.py`
  and `tests/test_loop.py` green.

## 3. Docs and the regression run

- [x] 3.1 `docs/design/modules.md`, `state.py`'s entry: a failure to open or make
  `lado.db` carries notes with SQLite's extended code, the step, the files and the holders.
  CHANGELOG.md under `## 0.52.0 (unreleased)`, Improved (docs/release.md's groups have no
  Changed): when LADO cannot open its
  database ("database is locked", "disk I/O error"), the error now says SQLite's exact
  cause, which database files there are and which programs have it open. Check: read
  against the code.
- [x] 3.2 The regression run: `make lint`, `make test`, `openspec validate
  database-open-diagnostics --strict` and the trial archive. Check: the numbers in the
  build report.

## 1. Red first

- [x] 1.1 The unit test of design D5 "every switch to WAL runs under `_making`" in
  `tests/test_state.py` (connect and migrate on a 0-byte `lado.db`). Check: red on `main`'s
  code; command and output in the build report.
- [x] 1.2 The integration test of D5 "a second process waits for the maker",
  `tests/integration/test_state_first_open.py`, marker `integration`. Check: red on
  `main`'s code with `uv run pytest -m integration -n0 tests/integration/test_state_first_open.py`;
  output in the build report.

## 2. The fix

- [x] 2.1 `state.py`: `_open(wal=...)` (D1), the fast path of `_opened` (D2), `migrate()`
  without the switch (D3); docstrings say that only a holder of `_making` switches. Check:
  1.1 and 1.2 green; `tests/test_state.py`, `tests/test_state_kept.py`, `tests/test_loop.py`
  green; the garbage-database test's step updated (D5).

## 3. The review's leftovers

- [x] 3.1 `_noted`: the retried time only for the WAL step; holder commands shortened and
  cut at 160 with `…` (D4); `_opened` closes its connection on a failure (D4). Check: the
  unit tests of D5 for each, red first where they can be.

## 4. Docs and the regression run

- [x] 4.1 `docs/design/modules.md`, `state.py`'s entry: only a holder of `_making` switches
  a new `lado.db` to WAL; the fast path takes a database in WAL at this schema; the holder
  command's form. CHANGELOG.md under `## 0.52.0 (unreleased)`, Fixed: the first start no
  longer fails now and then with "disk I/O error" or "database is locked" when two LADO
  programs open the new database at once; and the Improved line on the notes says Python
  3.11 and later (D4). Check: read against the code.
- [x] 4.2 The regression run: `make lint`, `make test`, the integration file of 1.2 with its
  marker, `openspec validate database-wal-switch-under-lock --strict` and the trial
  archive. Check: the numbers in the build report.

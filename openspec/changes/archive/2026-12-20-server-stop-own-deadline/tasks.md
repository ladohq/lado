## 1. Red first

- [x] 1.1 The hang of D8 in `tests/integration/fake_provider.py` and the integration test of
  a hung server's stop (D8), run on `main`'s code in both modes. Check: red with
  `did not end in 10s`, the command and output in the build report.
- [x] 1.2 `test_the_server_stops_with_a_stream_open` rewritten (D7), red with the hub's
  `close` made a no-op locally (not committed), green without. Check: both outputs in the
  build report.

## 2. The server's own deadline

- [x] 2.1 The chain of constants (D1) and the joint join (D2) in `server/run.py`. Check:
  the unit tests of D1 and D2 in `tests/test_server_run.py`; the existing tests of
  `tests/test_server_run.py` and `tests/test_server.py`.
- [x] 2.2 The deadline armed at the stop signal (D3) and the forced end (D4, D5) in
  `server/run.py` and `server/app.py`. Check: the unit tests of D3 and D4; 1.1 green in
  both modes; `tests/integration/test_server_process.py` and
  `tests/integration/test_event_stream.py` in both modes.

## 3. The tests' teardown

- [x] 3.1 `take_down`'s failure with the end of `server.log`, the conftest's warning on a
  forced end (D9). Check: a unit test of `take_down`'s text with a `keep_down` that raises;
  the warning seen once in a local run of 1.1's test with the forced end left to the
  conftest.

## 4. Docs and the regression run

- [x] 4.1 `docs/cli.md` (what a stop waits for: 1 s, then 4 s together; the server ends
  itself after 8 s, writing its threads to `server.log`), `docs/design/modules.md`
  (`server/run.py`'s stop), the module docstring of `server/run.py`, CHANGELOG.md under
  `## 0.52.0 (unreleased)`, Fixed: `lado update` and `lado server stop` no longer refuse
  when the server's stop hangs. Check: read against the code.
- [x] 4.2 The regression run: `make lint`, `make test`, the changed integration files with
  `-m integration` in both modes (`--agent-api server` and `--agent-api inprocess`),
  `openspec validate server-stop-own-deadline --strict` and the trial archive. Check: the
  numbers in the build report.
- [ ] 4.3 Manual check: the lead on lado-check (Linux) first, then the human's Mac: start
  `lado ui`, stop it with `lado server stop` (under 1 s, exit 0); start a server with a
  hang (as in 1.1) and stop it (returns within about 8 s, `server.log` names the hang and
  its threads). Check: the checklist and its results in the build report.
  Not done before the merge: the Linux run on lado-check passed; the human's Mac run is
  left to the human, who approved the merge knowing it (2026-12-20).

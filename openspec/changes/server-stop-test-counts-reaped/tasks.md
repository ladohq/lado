## 1. The race shown by hand (not committed)

- [ ] 1.1 Before the fix, in `$TMPDIR` (outside the tree), the probe of AC-2: `reaper.py`, a
  subreaper (`prctl(PR_SET_CHILD_SUBREAPER)`) that runs `lado ui --no-open --port 0`, prints
  its exit code, then waits for each child to end (`os.waitid(P_ALL, 0, WEXITED | WNOWAIT)`)
  and reaps it after `random.uniform(0.05, 0.15)` s; and `probe.py`, which sets its own
  `LADO_HOME` and `LADO_TMUX_SOCKET`, and per round starts `reaper.py`, reads the pid from
  `server_run.running()`, calls `server_run.stop()`, then runs the old helper's two reads
  (signal 0, then `ps -o stat= -p <pid>`) and counts rounds where signal 0 succeeded and `ps`
  printed nothing. Run 80 rounds with the project's Python while 16 `sh -c 'while :; do :;
  done'` loops keep the CPUs busy (stop them afterwards). Expect at least one such round
  (the analyst's run: 1 of 80); if none, raise the rounds. Quote the counts in the build
  report (AC-2).

## 2. The test helper

- [ ] 2.1 `tests/integration/test_server_process.py`, `alive(pid)`: after a successful signal
  0, return False when `ps -o stat= -p <pid>` prints nothing or a state starting with `Z`;
  a short comment says that init may reap the zombie between the signal and `ps` (AC-1).
- [ ] 2.2 Rerun the probe of 1.1 with the new rule for the second read: no round counts the
  server alive. Quote the counts (AC-2).
- [ ] 2.3 Under the same CPU load, `test_stop_returns_once_the_servers_process_has_ended`
  alone 30 times in a row (`uv run pytest -m integration -n0 "<node id>"` in a shell loop
  stopping at the first failure, each exit status read, not piped), then
  `uv run pytest -m integration -n auto tests/integration/test_server_process.py` once; all
  pass (AC-3). The build report gives the counts.

## 3. Checks

- [ ] 3.1 `make lint` passes (AC-4).
- [ ] 3.2 `openspec validate server-stop-test-counts-reaped --strict` and the trial archive
  (settings, Checks) pass (AC-4).
- [ ] 3.3 The pull request's description explains the cause and that LAD-385 is a separate
  cause; CI green without reruns of failed jobs, the smoke macOS kilo included (AC-4).

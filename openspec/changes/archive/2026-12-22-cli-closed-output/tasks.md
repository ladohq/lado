## 1. Red first

- [x] 1.1 `tests/test_cli_closed_output.py`: a helper runs `sys.executable -m lado.cli
  <args>` with the test's `LADO_HOME`, stdout on an `os.pipe()` whose read end is closed
  before the child starts, stderr captured. Cases: `lado log <session>` of a session with
  a few entries (made through `state`), `lado ls`, `lado --version`, `lado --help`. Each:
  exit 141, empty stderr, no `errors.jsonl`. Check: red on `main`'s code (log: exit 1,
  traceback, a `cli:log` line; the others: exit 120, "Exception ignored"); command and
  output in the build report.
- [x] 1.2 In the same file, in-process: `cli.main` with a command whose `func` raises
  `BrokenPipeError` while `sys.stdout` is an open pipe (its reader kept open) re-raises it
  and `errors.jsonl` has a line at `cli:<command>` with type `BrokenPipeError`. Check:
  green before and after the fix (it guards against hiding real errors).

## 2. A closed stdout ends the command quietly

- [x] 2.1 `cli.main` per design.md D1-D4: the flush after `args.func`, `except
  BrokenPipeError` before the catch-all with the stdout check (D2), `/dev/null` onto
  stdout's descriptor and return 141; argparse's output covered (D3); the internal
  commands' dispatch unchanged. A comment says why. Check: 1.1 green, 1.2 green.

## 3. Docs and the regression run

- [x] 3.1 `docs/cli.md`: a paragraph that any `lado` command whose output's reader closes
  (`| head`, `| grep -q`) ends quietly with exit 141 and journals nothing; CHANGELOG.md
  under `## 0.52.0 (unreleased)`, Fixed: `lado log … | head` and other commands piped into
  a reader that stops early end quietly, without a traceback or a false error in LADO's
  error journal. Check: read against the code.
- [x] 3.2 The regression run: `make lint`, `make test`, `openspec validate
  cli-closed-output --strict` and the trial archive. Check: the numbers in the build
  report. Manual: `lado log <session> | head -1` on the human's Mac prints one line and
  nothing else.

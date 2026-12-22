Task: LAD-394

## Why

`lado log <session> | head` (or `| grep -q …`) writes a false error into LADO's error
journal: once the reader has closed the pipe, the next `print(..., flush=True)` in
`log.show` raises `BrokenPipeError`, `cli.main`'s catch-all journals it as `cli:log` and
the command ends with a traceback. Seen on a Mac on 2026-12-11 in the manual checks of
LAD-390 and before in LAD-389. The false line pollutes the journal and can reach the error
statistics as a real failure.

Symptom, reproduced on `main` (3916ee67), with a pipe whose reader is closed before the
command writes:

- `lado log <session>` with entries: a `BrokenPipeError` traceback, exit 1, and a line in
  `errors.jsonl` at `where` `cli:log`.
- `lado --help`, `lado --version`, `lado ls`, `lado stats`, `lado kits`, `lado doctor`:
  `Exception ignored on flushing sys.stdout: BrokenPipeError: [Errno 32] Broken pipe` on
  stderr and exit 120, no journal line: their output sits in stdout's buffer (a pipe is
  block-buffered) and fails only at the interpreter's exit flush, after `cli.main` has
  returned. A longer output (over the 8 KiB buffer) fails inside the command instead and
  is journaled as `lado log` is; so does `lado artifacts show` / `get` of a long artifact.

Cause: Python ignores SIGPIPE, so a write to a pipe without a reader raises
`BrokenPipeError` instead of ending the process as standard command-line tools end; LADO
handles it nowhere, so it is either an "unexpected exception" of `cli.main` or noise at
shutdown.

Options weighed:

- A (taken): `cli.main` treats a closed standard output as a normal end, for every command
  it dispatches: it flushes stdout before it returns (so the buffered case fails inside
  its `try`), and on `BrokenPipeError` whose stdout is the one closed it journals nothing,
  prints nothing, points stdout at `/dev/null` so the exit flush is quiet, and exits 141
  (128 + SIGPIPE, what a shell shows for a standard tool killed by SIGPIPE). A
  `BrokenPipeError` while stdout is still open (a pipe to a child process, a socket) stays
  an unexpected exception: journaled, traceback. Long-term cost: one handler and one small
  check in one function; every present and future command is covered without code of its
  own.
- B: restore SIGPIPE's default (`signal.signal(SIGPIPE, SIG_DFL)`) at the CLI's start.
  Rejected: the signal kills the process on *any* broken pipe, a child's or a socket's
  too, so real errors would vanish without a journal line (no silent drops), and the same
  `cli.main` runs LADO's long-lived processes (`lado server` and its sockets).
- C: catch `BrokenPipeError` in `log.show` only. Rejected: leaves `artifacts show/get`,
  `ls`, `stats`, `--help` and every future command with the same fault.

## What Changes

- `src/lado/cli.py` (`main`): after `args.func(args)` returns, `sys.stdout.flush()` inside
  the same `try`; a new `except BrokenPipeError` before the catch-all: when stdout is the
  closed stream (design.md D2), point stdout's descriptor at `/dev/null`, journal nothing,
  print nothing, return 141; otherwise fall through to the catch-all's journal and
  re-raise. The same for argparse's own output (`--help`, `--version`, `parser.print_help()`
  of a bare `lado`): they run before that `try`, so `main`'s dispatch is wrapped so they
  are covered too (D3).
- Tests, red first (tasks.md 1).
- Docs: `docs/cli.md` (a closed reader ends any command quietly, exit 141),
  the error-journal spec (a new requirement), CHANGELOG.md under `## 0.52.0 (unreleased)`,
  Fixed.

What the user sees: `lado log s | head`, `lado ls | grep -q x`, `lado artifacts show … |
head` and the rest end quietly as `cat … | head` does: no traceback, no "Exception
ignored" line, no line in the error journal, exit 141 under `set -o pipefail` as for a
standard tool.

## Scope

- `src/lado/cli.py` (`main`).
- Tests: `tests/test_cli_closed_output.py` (new).
- Docs: `docs/cli.md`, CHANGELOG.md.

## Out of scope

- LADO's internal processes dispatched before `main`'s `try`: `lado mcp`, `lado hook`,
  `lado loop`, `lado login-wait`. Their stdout is read by an agent CLI or a tmux window,
  not by a human's pipe; a broken one there is a real failure and stays journaled by their
  own handlers as today.
- A command whose reader closes halfway through its work (e.g. `lado stop --all | head`)
  still stops at that write, as it does today with a traceback and as a standard tool
  killed by SIGPIPE does; making such commands finish their work without a reader is
  another change.
- A closed standard error: nothing reported it; unchanged.
- Options B and C: see Why.

## Impact

- Version: patch (a fix; no new CLI option, MCP tool or schema change; the exit code of a
  command whose reader closed changes from 1 or 120 to 141).
- Providers: none; the CLI's own output, the same under every agent CLI.
- Live tests: not needed.
- Specs: `error-journal` gets a requirement on a closed standard output.

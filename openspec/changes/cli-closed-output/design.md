## Context

`cli.main` dispatches a command with `return args.func(args)` inside a `try` whose
catch-all journals any exception (`telemetry.record(f"cli:{_where(args)}", exc)`) and
re-raises it. Python ignores SIGPIPE, so a write to a pipe whose reader is gone raises
`BrokenPipeError` (an `OSError` with `errno.EPIPE`). Output printed without a flush stays in
stdout's buffer and fails only at the interpreter's exit flush, after `main` returned.

## Decisions

### D1. One handler in `cli.main`, not per command

All commands are covered by `cli.main`'s dispatch, so the fix lives there: `sys.stdout.flush()`
right after `args.func(args)` returns, still inside the `try`, and an
`except BrokenPipeError` placed before `except Exception`. Commands keep printing as they
do. Why: one source of truth, and a future command needs nothing to be right.

### D2. Only stdout's own closed reader is a normal end

A `BrokenPipeError` is taken as "the reader closed stdout" only when stdout itself is
broken: `select.poll` on `sys.stdout.fileno()` with `POLLOUT` reports `POLLERR` or
`POLLHUP` (Linux reports `POLLERR` for a pipe without a reader, macOS `POLLHUP`; both for a
closed socket), or, as a second test, a retry of `sys.stdout.flush()` raises
`BrokenPipeError` again (the failed bytes stay in the buffer; a write larger than the
buffer goes past it and leaves nothing to retry, so the second test then misses and only
poll tells). Any failure of the check
itself (no `fileno`, `ValueError`, `OSError`) counts as "not stdout's". Otherwise the
exception is a real one: journaled and re-raised as before. Why: the task asks not to hide
real errors; a broken pipe to a child process or a socket inside a command must still be
journaled.

### D3. argparse's own output is covered too

`--help`, `--version` and the help of a bare `lado` are printed by argparse during
`parse_known_args` or before the `try` and fail at the exit flush. The developer wraps
`main`'s body (a private `_main` called from `main`, or an outer `try`) so the same flush and
handler cover them, without moving the dispatch of the internal commands of the Out of
scope (`mcp`, `hook`, `loop`, `login-wait`) under it: those keep their own handling.
`SystemExit` from argparse (`--help`, `--version`, a usage error) is caught only to flush
stdout first and is re-raised with its code when the flush succeeds.

### D4. Quiet end: `/dev/null` and exit 141

On a closed stdout the handler opens `os.devnull` and `os.dup2`s it onto
`sys.stdout.fileno()`, so the pending bytes and the interpreter's exit flush go nowhere
silently, prints nothing on stderr and returns 141 (128 + `signal.SIGPIPE`), what a shell
reports for `cat` or `grep` killed by SIGPIPE, so `set -o pipefail` scripts see LADO as they
see standard tools. `telemetry.kick()` in `finally` still runs as for any human command.
Why not kill the process with SIGPIPE: a Python process cannot do so without restoring the
signal's default, which D2's distinction rules out, and 141 is what a shell shows either way.

### D5. Test layer: unit tests with a real pipe

The fault is one process writing to a pipe; no tmux, hook or second LADO process is
involved, so unit tests suffice: they run the real `lado` as a child process
(`sys.executable -m lado.cli …`, `LADO_HOME` of the test) with stdout on a pipe whose
reader is closed before it starts, and read its exit code, stderr and `errors.jsonl`. The
real-error case runs `cli.main` in-process with a command that raises `BrokenPipeError` while
stdout is an open pipe.

## Risks

- macOS's `poll` flags for a reader-less pipe are taken from its kernel's mapping
  (`EV_EOF` → `POLLHUP`); the flush retry of D2 is the fallback, and the human's Mac check
  (`lado log <session> | head -1`) confirms it before the merge.

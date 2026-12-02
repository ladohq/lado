"""A hook command for the smoke (test_hook_waits.py) that outlasts its limit: it appends
`start <event> <time> <its pid>` to the log, sleeps, appends `end <event> <time> <its pid>`,
and then runs the hook command it wraps, with its stdin.

    python slow_hook.py <log> <event> <seconds> <command...>

A CLI that kills the hook at its limit leaves the `start` without its `end`, and the pid
gone; one that does not wait for it goes on before the `end`. Standard library only, run
with `-I`."""

import os
import sys
import time
from pathlib import Path


def mark(log: Path, what: str, event: str) -> None:
    with log.open("a") as kept:
        kept.write(f"{what} {event} {time.time():.3f} {os.getpid()}\n")


log, event, seconds, *command = sys.argv[1:]
mark(Path(log), "start", event)
time.sleep(float(seconds))
mark(Path(log), "end", event)
os.execvp(command[0], command)

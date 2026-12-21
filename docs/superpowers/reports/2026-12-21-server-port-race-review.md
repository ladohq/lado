# LAD-420 server-port-race: review report

Pull request #463 `hotfix/lad-420-server-port-race` → `main`. Scale: hotfix. Head
reviewed: `e1b389bc`. `server_run.bind` takes EADDRINUSE from `listen` as a busy port, as
from `bind`: the socket is closed and the next port is tried; an exact `--port` fails
with `port N is busy; leave out --port to take a free one`. Other errors of `listen`
propagate. On Linux two `SO_REUSEADDR` sockets may both bind one port, and the busy port
shows only at `listen` (reproduced with two plain sockets). The unit test orders the race
on purpose by wrapping `server_run._bound`; it skips off Linux, where the holder's bind
fails first.

## Rounds

1. Local, precision, over `b49ea0e8..e1b389bc`, checked against the spec: no findings.
   External round 1 (Claude Code GitHub Action, read `run.py`, `test_server.py`,
   `docs/design/ui.md`, CHANGELOG.md; not the openspec files, checked locally): no
   blocking findings; two minor notes marked "no action needed" (the docstring and
   `ui.md` overlap; the `0.0.0.0` probe left as is).

External rounds used: 1 of 1. Result: converged; CI on `e1b389bc` green.

## Findings

- Confirmed: none. Refuted: none. Declined: none.

## Checks

`make lint` green; `make test` 7508 passed, 14 skipped; the new test red on main's
`run.py` (`OSError: [Errno 98] Address already in use` at `listen`), green on the
branch; `-k "port or busy"` 15 passed; `openspec validate server-port-race --strict` and
`openspec validate --specs --strict` green. PR CI: 39 checks pass, `ci-ok` green, smoke
on ubuntu and macOS for every provider green.

## Residual risk

- The new test runs only on Linux; on macOS the second `bind` already fails, which
  `bind` handled before.
- The original CI failure was rare, so a green smoke rerun proves nothing alone; the
  deterministic unit test is the proof.
- Integration, UI, container and smoke layers not run locally (CI ran them green). Live
  tests not needed: the change does not touch how LADO talks to agent CLIs.

# LAD-411 server-hints-and-resume-mode: review report

Pull request #455 `fix/lad-411-server-hints-resume-mode` → `main`. Scale: tweak, review
depth precision, widened for `self_update.py`'s resume order. Head reviewed: `fa900b16`.
`lado server` over a running server names what works (`lado ui`, the `lado ui --host
--port` that moves it, `lado server stop` or, with `server`-mode sessions, `--force`); a
server's start line precedes its start warnings in `server.log`; `lado update` resumes
each session in the mode it recorded, the server first when one recorded `server`, and
the printed resume command names `LADO_AGENT_API=<mode>` when it differs; a server the
update starts is labelled `started by update`; the cold start was measured, no code
changed for it.

## Rounds

1. Local, breadth over `origin/main...28fbee37` (spec, tests, silent failures, comments
   and docs, general and architecture against AGENTS.md; types skipped: no new types):
   F1-F3.
2. Local, precision over `28fbee37..fa900b16`: the F1 and F2 fixes checked, the test sees
   the container case, the other hint cases unchanged; nothing new.

External round 1 (Claude Code GitHub Action) on the whole diff `origin/main...fa900b16`:
read all five changed `src/` files; not the tests, docs or openspec, which were reviewed
locally. No defect; E1-E3.

External rounds used: 1 of 1 (tweak cap). Result: converged.

## Findings

- Confirmed, fixed:
  - F1 (important): in LADO's container the hint offered a `lado ui --host/--port` move
    that `lado ui` refuses there; it now says the container's `.env` sets the address
    (`2119cc0c`, test red first in `8072e9f9`:
    `tests/test_server_run.py::test_in_a_container_the_hint_moves_no_server`).
  - F2 (minor): the cold-start paragraph of docs/design/agent-api.md said "this change"
    (`2119cc0c`).
- Refuted:
  - E1: `_server_first` keys on mode and socket, `_resume` on mode alone. Both are written
    in one dict at every start (`runtime.py`), so no session has one without the other.
  - E2: `resume_command` omits the mode when it equals the printer's: by design (D4), as
    the socket prefix, and documented in docs/cli.md.
  - E3: the update's `lado start` / `lado loop` keep `LADO_STARTED_BY`: the integration
    test `test_update_resumes_each_session_in_the_mode_it_recorded_the_server_first` scans
    every process of its home and finds no label, green in both modes.
- Declined: F3 (minor): start warnings are lost when the start fails between the bind and
  the start line. The failure itself is reported, and the warnings concern a server that
  never served; the external reviewer agreed.

## Checks

- `make lint`: clean (both rounds). Unit tests of the changed files: 290 passed (round 1),
  `tests/test_server_run.py` 55 passed (round 2). Integration tests of the changed files:
  38 passed, 2 skipped in the default mode; 39 passed, 1 skipped with `--agent-api
  server`.
- `openspec validate server-hints-and-resume-mode --strict` valid; the developer's trial
  archive passed; after the archive `openspec validate --specs --strict`: 100 passed.
- The developer: `make test` 7472 passed, 14 skipped. CI on `fa900b16`: 33 of 33 green,
  `ci-ok` included.
- Cold start, median of 10, main against branch: LADO's container to `server.json` about
  0.6 s both; `lado-check` (Kilo, OpenCode) about 2.25-2.34 s both; macOS 0.546 s both.
  Branch within 10 % of main everywhere.
- Manual checklist: the developer in LADO's container, the lead on `lado-check` (Kilo,
  OpenCode) and the human on macOS (Claude Code) all passed with no product defect; each
  run fixed checklist defects only.

## Residual risk

- Not run locally by the reviewer: the full integration suites in both modes (CI ran them
  green).
- No live run: the change touches `runtime.py` (`resume_command`, the label at `ensure`)
  but not the hook path or `lado mcp`.

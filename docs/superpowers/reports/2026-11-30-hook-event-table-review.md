# LAD-334 hook-event-table: review report

Pull request #383 `fix/lad-334-hook-event-table` → `main`. Scale: tweak, review
precision. Head reviewed: `9f32c818`, base `5471b367`. docs/design/agents.md gets the
section "Hook events by CLI": for Claude Code, Codex CLI, and Kilo CLI with OpenCode, a row
per native hook event with its neutral event, class, limit, what the CLI does with the
output, past the limit and on an empty output, and the row's source. Codex's `SessionStart`
becomes a notification; a comment at `EVENT_CLASSES` says why the payload-only events keep
their defaults; a unit test compares the tables with `provider.events` and `event_class`.

The diff touches no business logic or user data: the code is one class entry
(`codex.py`) and a comment (`base.py`), read by nothing yet.

## Rounds

1. Local, precision, `5471b367..9f32c818`: the diff against the spec (every requirement
   and scenario of the delta has its code or test, `tasks.md` all checked, D1–D6 kept);
   every file:line reference of the tables opened by hand. One minor finding.

External 1, Claude Code GitHub Action (request 18:54:28Z, "Claude finished" 18:54:44Z,
comment 7288553930): read agents.md, base.py, codex.py and test_providers.py; not the
files of `openspec/changes/hook-event-table/` (text, checked locally and by
`openspec validate`). Four findings: one the same as F1, one confirmed, two refuted.

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | Claude Code's async rows (`PostToolUse`, `PostToolUseFailure`, `ElicitationResult`) say "none: async" under Limit, while the section's intro calls the column `Provider.hook_limit`, which gives 600 for them | minor | declined: wording only; "the CLI does not wait" is true, and neither behaviour nor the test is affected |
| F2 | The table test folds a duplicate row of one native event into a dict and does not check a row's eight cells | minor | declined: the test does what AC-5 asks (events, neutral events, classes); the rest is hardening beyond it |
| F3 | The note on a turn that ends on a model/API error cites `codex.py:64`, the sentence is on 66–67 | — | refuted: 64 starts the same comment block, cited as other blocks are |
| F4 | The "not checked" reasons of Codex's `Interrupt` and Claude Code's `SessionStart` rest on LADO's own limits, not on a check of the CLI | — | refuted: that is the stated reason, as AC-2 and the human's decision (no live runs) ask |

No blocker, no important finding.

## Checks

`make lint` green; `make test` 6501 passed, 1 failed, 14 skipped: the failure,
`tests/test_server.py::test_serve_closes_lados_folder_and_makes_its_files_600`, passed when
rerun alone with `-n0` (a flake, the diff does not touch the server);
`uv run pytest -n0 tests/test_providers.py -k "hook_event_table or event_class"` 24 passed;
`openspec validate hook-event-table --strict` valid, the trial archive 98 passed, 0 failed;
CI on `9f32c818` 27/27, `ci-ok` green. Not run locally (CI runs them): the smoke, the
integration and UI tests.

## Residual risk

- What a CLI does past the limit for every event but `Stop`, whether Kilo and OpenCode
  wait for the plugin's handlers, and whether a CLI runs `dispose` on exit are marked
  "not checked" in the tables with their reason.
- The "by hand" and "smoke" facts of the tables come from the build report and the
  providers' comments; the review did not repeat them.
- `providers/` changes (`codex.py`, `base.py`) without live runs: nothing reads the class
  yet, so no agent behaves differently.

## Found on the way

- The flake `tests/test_server.py::test_serve_closes_lados_folder_and_makes_its_files_600`
  under `make test -n auto` (local, 2026-11-30): its task search is the supervisor's.

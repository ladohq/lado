# LAD-330 hook-event-classes: review report

Pull request #376 `fix/lad-330-hook-event-classes` → `main`. Scale: tweak, review
precision. Head reviewed: `bb6b1134`. Every neutral hook event gets a class, "needs an
answer" or "notification" (`providers/base.py`, `EVENT_CLASSES`), a provider refines its
own native events (`Provider.event_classes`), and `event_class(provider, native)` gives the
class of a native event or refuses one the provider does not map. Nothing reads the class
yet: the hook's argv, output and the agents' statuses are unchanged.

## Rounds

1. Local, precision, `origin/main...7d5ea925`: F1.
2. Local, precision, the delta `7d5ea925..bb6b1134`: F1 fixed, no new finding.

External 1, Claude Code GitHub Action (request 09:28:10Z, "Claude finished" 09:29:17Z):
all code and tests read; not read only the three openspec documents (no risky code).
Five findings, all minor, answered on the pull request.

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | `PROMPT_SUBMIT` was a notification, though for a read-only agent the CLI waits for the hook while the turn's git snapshot is taken (`hooks._turn_start`) | important | fixed in `bb6b1134` by the human's choice: needs an answer; tests in `tests/test_providers.py`, seen red first (4 failed) |
| E1 | Codex `SessionStart` needs an answer, though Codex holds no first turn (`hold_first_turn` is Claude Code's alone) | minor | declined: errs on the safe side, nothing reads the class; moved to the per-CLI table of a later step |
| E2 | `CONVERSATION_START` needs an answer, though `handle` does not wait there | minor | declined: no native event maps onto it, so `event_class` never returns this default |
| E3 | `PROMPT_SUBMIT` needs an answer for every agent, though only a read-only one waits | minor | declined: the class goes by the event's name on purpose (the client knows only the name) |
| E4 | A shared `{}` default for `event_classes` | minor | declined: a `Mapping`, never mutated |
| E5 | A long line in docs/design/agents.md | minor | declined: cosmetic |

## Checks

`make lint` green; the class tests green; the developer's `make test` 6430 passed, 14
skipped; `openspec validate --strict` and the trial archive (96 passed) green; CI on
`bb6b1134` 27/27 including `ci-ok`.

## Not checked

- No manual check and no live run, by the epic's plan: data only, the hook's behaviour is
  unchanged. `providers/` changed (`base.py`, `claude.py`, `codex.py`,
  `opencode_family.py`).
- The classes rest on LADO's code, not on a check of each CLI by hand; the per-CLI table
  is a later change.

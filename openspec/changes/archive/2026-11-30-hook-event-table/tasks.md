## 1. Red first

- [x] 1.1 `tests/test_providers.py`: add `("codex", "SessionStart", providers.NOTIFICATION)` to
  `test_event_class_of_a_native_event`; seen red (`uv run pytest -n0 tests/test_providers.py -k
  event_class`), the failing line recorded in the build report (AC-4).
- [x] 1.2 `tests/test_providers.py`: the table test of design.md D6, parametrized over
  `providers.names()` (AC-5). Red at first as the section does not exist yet.

## 2. Codex's start and the comments

- [x] 2.1 `providers/codex.py`: `event_classes` gets `"SessionStart": base.NOTIFICATION`, its
  comment saying LADO prints nothing and holds nothing there (D3). Check: 1.1 green.
- [x] 2.2 `providers/base.py`: the comment at `EVENT_CLASSES` says why the payload-only
  events keep their entries (D4); the comment of `test_every_neutral_event_has_a_default_class`
  names the fake agent's use. Check: `make test`.

## 3. The table

- [x] 3.1 docs/design/agents.md: the section "Hook events by CLI" (D1), a row per native event
  of Claude Code, Codex CLI, Kilo CLI and OpenCode, filled from LADO's code and the facts
  already in agents.md and the providers' comments (D2), each with its source (AC-1, AC-2).
- [x] 3.2 Smoke run per installed CLI (`make test-smoke PROVIDER=<name>`) for the facts of D2;
  each such cell gets "<CLI> <version>, smoke, <date>"; what it cannot reach is "not checked"
  with the reason. Record the commands and results in the build report.
- [x] 3.3 The notes under the tables (AC-3: payload-only events, class by event not role); the
  paragraph on the classes names Codex's `SessionStart` among the refinements and points at the
  section. Check: 1.2 green; seen red once by changing one class of the table, then restored.

## 4. Checks

- [x] 4.1 `openspec validate hook-event-table --strict`, the trial archive, `make lint`,
  `make test` green; the pull request carries the check instructions of the brief (how to
  check the table against the code and repeat the smoke run, with `env | grep -E
  'LADO_|OPENROUTER|ANTHROPIC|CLAUDE_CODE'` and `unset` of leftovers); no CHANGELOG line.

# The Agent API protocol: implementation plan

**Goal:** the protocol between the client and server halves is a capability spec,
`openspec/specs/agent-api/spec.md` after the archive, and the design documents agree with it.

**Architecture:** documents only: the change `openspec/changes/agent-api-protocol/`, two edits
of `docs/design/`, and the prototype's draft pull request closed after the merge.

**Spec:** `openspec/changes/agent-api-protocol/` (proposal, the spec delta of `agent-api`,
`design.md` D1 to D16) and `docs/superpowers/specs/2026-12-01-agent-api-protocol-design.md`.

## Global constraints

- No code, test or CHANGELOG change; a patch.
- No step number of the plan's epic and no link to the epic's folder in the spec or these
  documents; every rule for any agent CLI and kit.
- The record's open items (Q-2, the socket in a container, the socket's parent folder), key
  rotation and the move of `hooks.main` stay open, referred to only.

## Task 1: the facts and the contradictions (tasks 1.1–1.2)

1. Check each fact of `design.md` "Context" against the code at the base: the hook limits
   of each provider, the two reserves, `MCP_READY_TIMEOUT`, `RETRY_DELAYS` and `_plan`,
   `tool_set`, `cache_key`, `COMMAND_TOOLS`, `state_path`.
2. Grep `openspec/specs/` for the spec's nouns; each hit is the one-process mode the Purpose
   names or agrees with the delta.
3. Tests: `openspec validate agent-api-protocol --strict`; the trial archive of the
   settings' Checks with `openspec validate --specs --strict` in the copy.

## Task 2: the documents (tasks 2.1–2.3)

1. `docs/design/agent-api.md`: the statuses of decisions 6 and 11 point to the spec.
2. `docs/design/agents.md`, "Hook events by CLI": the async rows' Limit cell and one note on
   the "not checked" rows.
3. Tests: `uv run pytest -n0 tests/test_providers.py -k hook_event_table` (the table's
   first three columns unchanged); `tests/test_agents_md.py` within `make test`; the grep of
   AC-4 finds nothing.

## Task 3: checks (task 3.1)

`make lint`, `make test`, the change's validation and the trial archive; `ci-ok` on the pull
request. No end-to-end test and no live run: nothing that runs changes. The per-requirement
test layers for the build of the server mode are in the design document, section 5.

## Task 4: after the merge (task 4.1)

The integrator closes draft pull request #388 with a comment naming the merged spec, the
record and this change's pull request, and deletes `prototype/lad-339-agent-api`.

## Regression run

`make test` (the unit suite, `-n auto`) and `make lint` locally; CI runs the rest on the pull
request. The documents change no code, so the count of tests is the base's.

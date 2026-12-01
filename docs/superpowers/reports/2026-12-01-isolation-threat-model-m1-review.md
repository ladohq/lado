# LAD-345 isolation-threat-model-m1: review report

Pull request #394 `fix/lad-345-threat-model` → `main`. Scale: tweak, documents only; review
depth: precision. Head reviewed: `b9ecb907`. Section 4 of
`docs/research/session-isolation-plan.md` (the threat model) is brought up to M1's gate: the
column M3, M0's results (E3, E9, E10, E14, E15), new threats T12-T17 (the setuid helper, the
Agent API's TCP port, root at the container's entry, the on-disk queue, the "refused" mark,
command lines in `ps`), a table "Closed on the way" (T18 `lado.db` across uids, T19 the
GitHub login's takeover), five notes and the open items referred to; the M1 row of section 7
and the names line follow.

## Rounds

1. `origin/main..3d1881b9`, local precision pass: section 4 matches the design byte for
   byte, 9 of 9 cells in T1-T17, links resolve, the AC-4 grep is empty; facts checked
   against M0's reports, the record's decision 10, the `agent-api` spec, `agent_token.py`,
   `providers/base.py` and the development plan. External Claude Code GitHub Action
   (17:29-17:30 UTC): 4 findings, triaged in PR comment 7319425866.
2. `3d1881b9..b9ecb907`, return from `merge_ok`, local precision pass over the three fixes
   the human asked for: 1 file, 12+/11-, nothing else touched; no new findings. No external
   round: the tweak's cap of 1 was used.

External rounds used: 1 of 1.

## Findings

- L1 (minor, fixed in `b9ecb907` by the human's decision): T16's "Today" cell described the
  "refused" mark, which 0.50.0 does not have yet; now "—", as T13-T15.
- E2 (minor, external, fixed in `b9ecb907`): note 4 described the queue as existing; now in
  the future tense ("From M2a …").
- E3 (minor, external, confirmed for T10 only, fixed in `b9ecb907`): T10's M4 cell lacked
  Docker Desktop; now "Docker Desktop: open". Refuted for T3, T5, T9.
- L2 (minor, found on the way, open): `docs/research/session-isolation-dev-plan.md`
  lines 865-866 quote T3's former M4 cell, whose meaning is now in the M3 column; out of
  scope, the human asked to change nothing more.

Refuted: E1 ("Today = 0.50.0" while unreleased: the design's D2), E4 (note 5 stricter than
the spec: the spec has the lost key's mark come from the server seeing its own key gone).
Declined: none.

The section differs from the change's `design.md` by the three fixes above, made by the
human's decision at `merge_ok`; the archive keeps the design as approved.

Metrics: 2 local rounds, 1 external, 0 substitute; 4 findings confirmed (2 local, 2
external), 2 refuted (external); 0 findings in code (documents only).

## Checks

`ci-ok` green on `b9ecb907`. The developer: `make lint` green, `make test` 6493 passed, 14
skipped, `openspec validate --strict` valid, trial archive 99/99. No manual check and no
live run: documents only.

## Residual risk

The cells for the stages after M1 are the plan's forecast, which no test checks; the facts
they rest on were checked against their sources. No code, `providers/`, `hooks.py`,
`mcp_server.py`, `runtime.py`, `agent_env.py` or `tests/live/` changed.

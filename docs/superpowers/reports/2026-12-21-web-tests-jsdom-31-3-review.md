# LAD-418 web-tests-jsdom-31-3: review report

Pull request #482 `fix/lad-418-jsdom-31-3` → `main`. Scale: tweak. Head reviewed:
`2a9770fc`. The web tests run on jsdom 31.3.0. The drag tests press a separator with the
mouse's pointer id (`pointerId: 1`), since jsdom 31.2+ throws `NotFoundError` from
`setPointerCapture` for any other id; `Splitter.tsx` calls `setPointerCapture` without
`?.`. `testSetup.ts` gives the suite a default `URL.createObjectURL` /
`revokeObjectURL`, since vitest 5.1.x's Blob bridge breaks on jsdom 31.3
(vitest-dev/vitest#12288). No UI defect: the UI e2e drags pass in Chromium.

## Rounds

1. Local, precision, over `origin/main...2a9770fc`, checked against the spec (AC-1..AC-6,
   tasks, decisions, scope) and the architecture against AGENTS.md. External round 1
   (Claude Code GitHub Action, all 10 files of the diff read): no findings.

External rounds used: 1 of 1. Result: converged; CI on `2a9770fc` green.

## Findings

- F1 (minor, declined): `proposal.md` says the default `URL.createObjectURL` stays right
  after vitest's fix, while `web/src/testSetup.ts` says to remove it once a vitest release
  has the fix. Text only; both behaviours are correct.
- F2 (minor, declined): `web/package-lock.json` was written by npm 10.9.9, which dropped
  the `libc` fields of the `@rolldown/binding-linux-*` entries, so `npm ci` on Linux
  installs both the gnu and the musl binding. An extra optional download only; the next
  Dependabot lockfile restores the fields.
- F3 (important, accepted by the supervisor): Dependabot did not confirm
  `@dependabot unignore jsdom` on #460 (closed; no reply to any command there). Main has
  jsdom 31.3 after the merge; check at the next weekly Dependabot web run and reopen #460
  to repeat the command only if a newer jsdom is out and not offered. Task 3.4 stays
  unchecked with this reason.
- Refuted: none.

## Checks

`make web` locally: 91 files, 2123/2123 passed. The developer's UI e2e drag tests
(`test_layout.py`, `test_artifacts_tab.py`, `test_chat.py`): 93 passed. PR CI on
`2a9770fc`: `ci-ok` green, 31 pass, smoke skipped by ci.yml's skip list.

## Residual risk

- The UI e2e drags were not rerun by the reviewer; CI's four ui shards are green.
- Dependabot's jsdom ignore state is unknown (F3).
- No change to `providers/`, `hooks.py`, `mcp_server.py`, `runtime.py`, `agent_env.py`
  or `tests/live/`: no live tests needed.

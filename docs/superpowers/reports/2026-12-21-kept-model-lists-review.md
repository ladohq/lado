# LAD-399 kept-model-lists: review report

Pull request #483 `hotfix/lad-399-kept-model-lists` → `main`. Scale: hotfix. Head
reviewed: `800bf5a0`. One in-process store (`model_lists.py`) keeps each agent CLI's list
of models, keyed by the CLI's fingerprint (its version and the files its list rests on),
for at most 10 minutes; a list is read again before any refusal, and the CLIs are read in
parallel. It runs in the LADO server and in an agent's `lado mcp`: the second
`list_models` answers from memory, checked end to end in both Agent API modes.

## Rounds

1. Local, precision, over `origin/main..f1626270`, widened to `runtime.py`, `providers/`
   and `model_lists.py`, checked against the spec (4 requirements and their scenarios
   covered by code and tests). External round 1 (Claude Code GitHub Action, read every
   risky file of `src/`): no blockers. CI red: F1.
2. Local, precision, over `f1626270..800bf5a0` (one test, 3 lines): the fix is exactly
   what was needed. CI run 50873925967 on `800bf5a0`: 39/39, `ci-ok` green. No external
   round: the cap of 1 was used.

External rounds used: 1 of 1. Result: converged; CI on `800bf5a0` green.

## Findings

| ID | Source | Finding | Verdict | Fate |
|---|---|---|---|---|
| F1 | CI, reproduced locally | The launch window's new test depended on Kilo installed on the machine | confirmed, important | fixed in `800bf5a0` (the test got `fake_clis`); the developer showed it red when re-reading on every input |
| F2 | local + external | `_name_cli` re-reads the lists lacking the name one after another, not in parallel | confirmed, minor | declined: no regression, only the refusal or other-CLI path |
| F3 | external | `_kept` and `_reading` are never cleared: one entry per distinct environment | confirmed, minor | declined: grows only when the environment changes, ~50 KB an entry |
| F4 | external | A volatile variable in the layers would miss on every call | refuted | the shell's own variables are dropped; two calls gave one hash; the server-mode integration test reads once for two calls |
| F5 | external | Relative `PATH`/`XDG_*` are stat-ed against the server's cwd | confirmed, minor | declined: values are absolute in practice; worst case one extra read or a list up to 10 minutes old, no refusal rests on it |
| F6 | external | `provider.model_list` may raise | refuted as a defect | the lock is released, nothing kept, the error reaches the caller as before |
| F7 | external | Edits to other files in `<CLI>_CONFIG_DIR` are not seen | confirmed, minor | declined: by design (10-minute ceiling, re-read before refusal) |
| F8 | external | Pool threads do not inherit contextvars | refuted | environments are computed in the caller's thread before the pool |
| F9 | local measurement | Kilo rewrites `models.json` during its own read when it refreshes its catalog: one extra read | confirmed, minor | declined: a human's edit during a read could not be seen otherwise |
| F10 | local | "Read again" serves the next `list_models` only when the window's environment matches the session's | not verifiable | residual risk: up to 10 minutes of the session's own kept list, no refusal rests on it |

## Not checked

- The full integration, UI, smoke and live layers were not run locally (CI ran them, 39/39).
- Live tests (real models) were not run; `providers/` and `runtime.py` changed.
- The measurement on lado-check (median below 5 s over 5+ calls) is left for after the merge.
- Kilo's catalog refresh period is unknown (F9).

## Open question

Saving the default model in Settings → Agent CLIs checks the name against the window's
list kept up to 10 minutes (was 60 s). Recommendation: keep it; "Read again" clears it,
and a real launch always re-reads before a refusal.

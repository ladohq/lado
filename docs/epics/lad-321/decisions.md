# Decisions: Session isolation, M1 — Agent API groundwork (LAD-321)

| Date | Where (step, gate) | Question | Options | Recommended (by whom) | Decided (by whom) | Taken? |
|---|---|---|---|---|---|---|
| 2026-11-28 | intake, #8901 q1 | The epic's key and tracker task | lad-321, LAD-321 is the epic; step tasks created one at a time on the human's "yes, create" | lad-321 (lead) | lad-321 (human) | yes |
| 2026-11-28 | intake, #8901 q2 | Branch strategy | each step into main; an epic branch | into main, every step releasable (lead) | into main (human) | yes |
| 2026-11-28 | intake, #8901 q3 | Steps in parallel | two at once (M1-1 and M1-4), then M1-10; one after another | two at once (lead) | the human asked whether parallel is worth it; settled in round 2, #8915 q1 | n/a |
| 2026-11-28 | intake, #8901 q4 | Live tests with real models | by hand on live.yml before the merge of M1-2 and M1-3 only | M1-2 and M1-3 only (lead) | live tests are a must and as often as possible; the Claude Code subscription may be used; other CLIs or models through OpenRouter, kept cheap; the smoke tests must be reviewed and improved so they really work and help (human) | no |
| 2026-11-28 | intake, #8901 q5 | Where the prototype M1-6 runs (needs Docker; LADO's container has none) | the human's Mac runs the worker's script; CI; Docker in LADO's container | the human's Mac (lead) | a separate Mac of the human; Linux and Windows can be found if needed (human) | yes |
| 2026-11-28 | intake, #8901 q6 | The prototype's draft PR in the public repository | draft PR "prototype, do not merge" on ladohq/lado, closed after its findings are in the spec | as in the plan (lead) | as recommended (human) | yes |
| 2026-11-28 | intake, #8901 (human's own) | Manual checks | — | — | a mandatory manual check as often as possible, done by the human on another machine with another agent; the lead prepares a detailed checklist for it each time one is needed (human) | n/a (the human's own) |
| 2026-11-28 | intake, #8915 q1 | Steps in parallel or one after another | two at once; strictly one after another | one after another: each step merged and checked by hand before the next; M1-1/M1-2/M1-3 share files (lead, revised) | one after another (human) | yes |
| 2026-11-28 | intake, #8915 q2 | The safety net first | two steps before any code change: (a) review and fix the smoke tests, (b) live tests often and cheap (Claude Code on the subscription from LADO's container, the other CLIs on a cheap OpenRouter model, a rule when to run them); order then net → M1-10 → M1-4 → M1-1 → M1-2 → M1-3 → M1-5 → M1-6 → M1-8 → M1-7 → M1-9 | in the epic, first (lead) | as recommended (human) | yes |
| 2026-11-28 | intake, #8915 q3 | OpenRouter spending ceiling | no limit; a ceiling; measure the cost of one run per CLI first | measure first, a ceiling such as $10 for the epic (lead) | $10 for the epic for now, to be raised or lowered when needed; the account holds a small sum (human) | yes |
| 2026-11-28 | intake, #8915 q4 | Live runs on the shared Claude subscription | every review round; once per step before the merge | once per step before the merge (lead) | as recommended (human) | yes |
| 2026-11-28 | intake, #8915 q5 | Manual checks | a checklist for every step that changes code (not M1-5, M1-7, M1-8, M1-9), before the merge, on a build of the PR's branch, written for an agent on the other machine; both native and Docker installs where the step touches them | as listed (lead) | as recommended (human) | yes |
| 2026-11-28 | plan, plan-review visits 1–3 | The critic's findings P1–P17 (S1 built on the smoke's existing scripted turns, S6 split into S6a/S6b, update checks by `uv tool install` and a restart with `lado update` an open check until the RC, budget rule, S9 thresholds) | fix each | fix each (critic) | fixed, approved at plan_ok #642 (human) | yes |

Epic: plan_ok #642 — approved as recommended (open questions 1, 3, 4 and `lado update` checked at the RC, as recommended)
S1: question #8928, gates #643, #644 — approved as recommended
S2: gate #645 (step_ok), question #8958, gates #647, #648 — approved as recommended; question #8969 (token file) — done by the human; live.yml on main after the merge green (run 46255681879)
S3: gate #649 (step_ok), question #8990 (option A: own files 600, no umask change; scale tweak), gates #650 (design_ok), #652 (merge_ok) — approved as recommended; question #9018 dismissed (moot); manual check by the human passed (#9040, native macOS and Docker)
S4: gate #654 (step_ok) — approved as recommended

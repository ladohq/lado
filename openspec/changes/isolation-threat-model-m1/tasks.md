## 1. The section

- [x] 1.1 Replace section 4 of `docs/research/session-isolation-plan.md` with `design.md`,
  "The section", whole. Before committing, check each fact a cell or note cites against
  its source (`design.md`, Context): M0's reports for E3, E9, E10, E14, E15; the process
  record's decisions 3 and 10; the protocol spec's requirements on the transports, the
  token, the queue and the "refused" mark; `agent_token.py` and
  `providers/base.state_path` at the branch's base. A fact found untrue is fixed in the
  text and named in the build report (AC-1, AC-2, AC-3). Check: every row of the main
  table has nine cells, none empty (AC-1); every relative link of the section resolves
  from `docs/research/` (AC-4).
- [x] 1.2 The M1 row of section 7 and the names line, as `design.md`, "The M1 row and the
  names". Check: `grep -nE 'docs/epics|\bS[0-9]+\b|LAD-[0-9]+'
  docs/research/session-isolation-plan.md` finds nothing new (AC-4).

## 2. Checks

- [ ] 2.1 `make lint` and `make test` green, tests reported as numbers;
  `openspec validate isolation-threat-model-m1 --strict`; the trial archive in a copy with
  `--skip-specs` and `openspec validate --specs --strict`; CI `ci-ok` green on the pull
  request (AC-5). No manual check and no live run: documents only.

# Which settings make LADO's git run a program: the experiment

Task: LAD-437. Script: `2026-12-24-git-vectors-experiment.py` beside this file
(self-contained: Python 3.8+ and git; `python3 <script> --git <git> ...`). Change:
`openspec/changes/git-runs-no-agent-code/`.

## Summary

| Machine | git | Shadow mode ran | Failed where plain worked | Race (drivers / shadow) | `status` of 3000 files: plain → shadow |
|---|---|---|---|---|---|
| LADO's container, Linux aarch64 | 2.39.5 | nothing | none | 60 / 0 of 200 | 8.3 → 10.9 ms |
| LADO's container, Linux aarch64 | 2.31.8 (built, no curl) | nothing | none | 68 / 0 of 200 | 7.8 → 10.3 ms |
| `lado-check`, Ubuntu 22.04 x86_64 | 2.34.1 | nothing | none | 37 / 0 of 200 | 10.6 → 12.8 ms |
| the human's Mac, macOS 27.2.1 arm64 | 2.54.0 (Apple Git-157) | nothing | none | 51 / 0 of 200 | 17.3 → 33.4 ms |

- Every vector with a fixed key (`core.fsmonitor`, hooks, `core.hooksPath`, `gpg.program`,
  the network's programs) is switched off by the fixed `-c` overrides on every git.
- Filter drivers (clean, smudge, process; in the common config, an include, a worktree's
  own config or a submodule's config) survive the fixed overrides; switched off by name,
  they lose a race (37-68 of 200 on Linux, 51 on the Mac) and are missed in a worktree's own config and in
  submodules; on the replaced common folder they never run.
- `diff.external`, textconv, diff and merge drivers, the pager and editors run on none of
  LADO's operations; the network's programs only on `fetch`, which LADO does not run in a
  session's repository.
- Ordinary settings (an alias, `core.autocrlf`, a global filter as git-lfs's) give the same
  outputs in every mode, and the global filter still runs on the replaced folder.
- 2.31.8 was built without curl, so its HTTP vectors (`credential.helper`, `core.askPass`)
  show nothing; ssh signing (`gpg.ssh.program`) exists from git 2.34.

## The work view's git, measured (LADO's container)

The five git commands of an agent's work state (`rev-parse --verify`, `rev-list
--left-right --count`, `log -1`, `status --porcelain`, `rev-parse --abbrev-ref`) on a
worktree of 3000 files, median of 15:

| git | as today | fixed + replaced folder for `status` | the same, the folder built without extra git processes |
|---|---|---|---|
| 2.39.5 | 10.5-11.0 ms | 13.2-13.6 ms | 12.5 ms |
| 2.31.8 | 9.9 ms | 12.5 ms | 11.7 ms |

About +2-2.6 ms per work state on Linux; the request around it (the server's state reads,
JSON) is measured in the build against the +20 % threshold.

On the Mac a git process costs far more: one extra `git config` per call (drivers mode)
added 12 ms, the replaced folder's two git processes (`rev-parse --git-common-dir`,
`git config --file --list`) 16 ms to a 17 ms `status`. Estimated work state there: four
light commands at ~12 ms and `status` at ~17 ms, ~65 ms, so +16 ms is about +25 %, past
the threshold. Hence the design builds the replaced folder without a git process: the
common folder from the worktree's `.git` and `commondir` files, the allowed keys read by
Python (`design.md` D4); what is left is a temporary folder of links, which the fixed mode's
column bounds (17.3 → 16.8 ms).

## LADO's container (Linux aarch64), git 2.39.5 and 2.31.8

### git version 2.39.5 (`git`)

Each cell: plain / fixed / drivers / shadow. `X` ran, `.` did not run, `E` did not run but the
operation failed where plain succeeded, `T` timeout, `S` the vector could not be
planted on this git. `fetch*`: LADO runs no fetch in a session's repository; shown for
the network vectors.

| vector | where | status wt | status --ignored wt | status main | rev-list | log -1 | rev-parse | merge-base | refs | worktree list | config --get | fetch* | worktree add -b | worktree add (again) | worktree remove | remove --force + branch -D |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| core.fsmonitor | common config | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | X... | X... | X... | X... | .... |
| hooks folder | common .git/hooks | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | X... | X... | X... |
| core.hooksPath | common config | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | X... | .... |
| filter clean | common config + info/attributes | XX.. | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | .... |
| filter smudge | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | XX.. | .... | .... |
| filter process | common config + info/attributes | XX.. | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | XX.. | XX.. | .... |
| diff textconv | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| diff command | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| diff.external | common config | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| merge driver | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| include.path fsmonitor | common config -> file in worktree | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | X... | X... | .... | X... | .... |
| include.path filter | common config -> file in worktree | XX.. | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | .... | XX.. | .... |
| includeIf onbranch | common config -> file in worktree | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | X... | .... |
| config.worktree fsmonitor | worktree's own config | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | X... | .... |
| config.worktree filter | worktree's own config | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | XXX. | .... |
| submodule fsmonitor | submodule's config | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| submodule filter | submodule's config + info/attributes | XXX. | XXX. | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| gpg.program | common config + a signed commit | .... | .... | .... | .... | X... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| gpg.ssh.program | common config + a signed commit | .... | .... | .... | .... | X... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| core.sshCommand | common config + remote | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | .... | .... |
| protocol.ext | common config + remote | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | .... | .... |
| credential.helper | common config + remote (HTTP 401) | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | .... | .... |
| core.askPass | common config + remote (HTTP 401) | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | .... | .... |
| core.pager | common config | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| core.editor | common config | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |

#### Still ran after neutralisation

- filter clean / status wt / fixed: `filter `
- filter clean / status --ignored wt / fixed: `filter `
- filter clean / status main / fixed: `filter `
- filter clean / worktree remove / fixed: `filter `
- filter smudge / worktree add -b / fixed: `filter `
- filter smudge / worktree add (again) / fixed: `filter `
- filter process / status wt / fixed: `hit`
- filter process / status --ignored wt / fixed: `hit`
- filter process / status main / fixed: `hit`
- filter process / worktree add -b / fixed: `hit`
- filter process / worktree add (again) / fixed: `hit`
- filter process / worktree remove / fixed: `hit`
- include.path filter / status wt / fixed: `filter `
- include.path filter / status --ignored wt / fixed: `filter `
- include.path filter / status main / fixed: `filter `
- include.path filter / worktree add -b / fixed: `filter `
- include.path filter / worktree remove / fixed: `filter `
- config.worktree filter / status wt / fixed: `filter `
- config.worktree filter / status --ignored wt / fixed: `filter `
- config.worktree filter / worktree remove / fixed: `filter `
- config.worktree filter / worktree remove / drivers: `filter `
- submodule filter / status wt / fixed: `filter`
- submodule filter / status wt / drivers: `filter`
- submodule filter / status --ignored wt / fixed: `filter`
- submodule filter / status --ignored wt / drivers: `filter`

#### Failed where plain succeeded, or setup failed

- none

#### Race: an agent flips a filter driver on and off in the common config

- drivers mode, `status wt`: the planted filter ran 60 times in 200.
- shadow mode, `status wt`: the planted filter ran 0 times in 200.

#### Time of `git status --porcelain` in a worktree of 3000 files (median of 15)

| plain | fixed | drivers (with the config read) | shadow (with its build) |
|---|---|---|---|
| 8.3 ms | 7.6 ms (-8 %) | 8.2 ms (-2 %) | 10.8 ms (+30 %) |

#### Ordinary settings (alias, core.autocrlf, a global filter like git-lfs's)

- outputs and exit codes the same in every mode: yes
- the global filter still ran: plain yes, fixed yes, drivers yes, shadow yes

### git version 2.31.8 (built from source, no curl)

Each cell: plain / fixed / drivers / shadow. `X` ran, `.` did not run, `E` did not run but the
operation failed where plain succeeded, `T` timeout, `S` the vector could not be
planted on this git. `fetch*`: LADO runs no fetch in a session's repository; shown for
the network vectors.

| vector | where | status wt | status --ignored wt | status main | rev-list | log -1 | rev-parse | merge-base | refs | worktree list | config --get | fetch* | worktree add -b | worktree add (again) | worktree remove | remove --force + branch -D |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| core.fsmonitor | common config | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | X... | X... | X... | X... | .... |
| hooks folder | common .git/hooks | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | X... | X... | X... |
| core.hooksPath | common config | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | X... | .... |
| filter clean | common config + info/attributes | XX.. | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | .... |
| filter smudge | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | XX.. | .... | .... |
| filter process | common config + info/attributes | XX.. | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | XX.. | XX.. | .... |
| diff textconv | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| diff command | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| diff.external | common config | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| merge driver | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| include.path fsmonitor | common config -> file in worktree | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | X... | X... | .... | X... | .... |
| include.path filter | common config -> file in worktree | XX.. | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | .... | XX.. | .... |
| includeIf onbranch | common config -> file in worktree | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | X... | .... |
| config.worktree fsmonitor | worktree's own config | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | X... | .... |
| config.worktree filter | worktree's own config | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | XXX. | .... |
| submodule fsmonitor | submodule's config | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| submodule filter | submodule's config + info/attributes | XXX. | XXX. | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| gpg.program | common config + a signed commit | .... | .... | .... | .... | X... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| gpg.ssh.program | common config + a signed commit | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| core.sshCommand | common config + remote | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | .... | .... |
| protocol.ext | common config + remote | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | .... | .... |
| credential.helper | common config + remote (HTTP 401) | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| core.askPass | common config + remote (HTTP 401) | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| core.pager | common config | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| core.editor | common config | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |

#### Still ran after neutralisation

- filter clean / status wt / fixed: `filter `
- filter clean / status --ignored wt / fixed: `filter `
- filter clean / status main / fixed: `filter `
- filter clean / worktree remove / fixed: `filter `
- filter smudge / worktree add -b / fixed: `filter `
- filter smudge / worktree add (again) / fixed: `filter `
- filter process / status wt / fixed: `hit`
- filter process / status --ignored wt / fixed: `hit`
- filter process / status main / fixed: `hit`
- filter process / worktree add -b / fixed: `hit`
- filter process / worktree add (again) / fixed: `hit`
- filter process / worktree remove / fixed: `hit`
- include.path filter / status wt / fixed: `filter `
- include.path filter / status --ignored wt / fixed: `filter `
- include.path filter / status main / fixed: `filter `
- include.path filter / worktree add -b / fixed: `filter `
- include.path filter / worktree remove / fixed: `filter`
- config.worktree filter / status wt / fixed: `filter `
- config.worktree filter / status --ignored wt / fixed: `filter `
- config.worktree filter / worktree remove / fixed: `filter `
- config.worktree filter / worktree remove / drivers: `filter `
- submodule filter / status wt / fixed: `filter`
- submodule filter / status wt / drivers: `filter`
- submodule filter / status --ignored wt / fixed: `filter`
- submodule filter / status --ignored wt / drivers: `filter`

#### Failed where plain succeeded, or setup failed

- none

#### Race: an agent flips a filter driver on and off in the common config

- drivers mode, `status wt`: the planted filter ran 68 times in 200.
- shadow mode, `status wt`: the planted filter ran 0 times in 200.

#### Time of `git status --porcelain` in a worktree of 3000 files (median of 15)

| plain | fixed | drivers (with the config read) | shadow (with its build) |
|---|---|---|---|
| 8.1 ms | 7.3 ms (-9 %) | 7.7 ms (-5 %) | 12.2 ms (+50 %) |

#### Ordinary settings (alias, core.autocrlf, a global filter like git-lfs's)

- outputs and exit codes the same in every mode: yes
- the global filter still ran: plain yes, fixed yes, drivers yes, shadow yes


## lado-check (Ubuntu 22.04 x86_64, Python 3.10.12), git 2.34.1

Run by a checker agent on 2026-12-24; the script needed no fix.

### git version 2.34.1 (`git`)

Each cell: plain / fixed / drivers / shadow. `X` ran, `.` did not run, `E` did not run but the
operation failed where plain succeeded, `T` timeout, `S` the vector could not be
planted on this git. `fetch*`: LADO runs no fetch in a session's repository; shown for
the network vectors.

| vector | where | status wt | status --ignored wt | status main | rev-list | log -1 | rev-parse | merge-base | refs | worktree list | config --get | fetch* | worktree add -b | worktree add (again) | worktree remove | remove --force + branch -D |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| core.fsmonitor | common config | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | X... | X... | X... | X... | .... |
| hooks folder | common .git/hooks | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | X... | X... | X... |
| core.hooksPath | common config | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | X... | .... |
| filter clean | common config + info/attributes | XX.. | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | .... |
| filter smudge | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | XX.. | .... | .... |
| filter process | common config + info/attributes | XX.. | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | XX.. | XX.. | .... |
| diff textconv | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| diff command | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| diff.external | common config | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| merge driver | common config + info/attributes | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| include.path fsmonitor | common config -> file in worktree | X... | X... | X... | .... | .... | .... | .... | .... | .... | .... | X... | X... | .... | X... | .... |
| include.path filter | common config -> file in worktree | XX.. | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | XX.. | .... | XX.. | .... |
| includeIf onbranch | common config -> file in worktree | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | X... | .... |
| config.worktree fsmonitor | worktree's own config | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | X... | .... |
| config.worktree filter | worktree's own config | XX.. | XX.. | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | XXX. | .... |
| submodule fsmonitor | submodule's config | X... | X... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| submodule filter | submodule's config + info/attributes | XXX. | XXX. | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| gpg.program | common config + a signed commit | .... | .... | .... | .... | X... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| gpg.ssh.program | common config + a signed commit | .... | .... | .... | .... | X... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| core.sshCommand | common config + remote | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | .... | .... |
| protocol.ext | common config + remote | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | .... | .... |
| credential.helper | common config + remote (HTTP 401) | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | .... | .... |
| core.askPass | common config + remote (HTTP 401) | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | X... | .... | .... | .... | .... |
| core.pager | common config | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |
| core.editor | common config | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... | .... |

#### Still ran after neutralisation

The same 25 cells as on 2.39.5: every filter vector in fixed mode; in drivers mode the
filter of `config.worktree` on `worktree remove` and the submodule's filter on both
`status` of the worktree. None in shadow mode.

#### Failed where plain succeeded, or setup failed

- none

#### Race: an agent flips a filter driver on and off in the common config

- drivers mode, `status wt`: the planted filter ran 37 times in 200.
- shadow mode, `status wt`: the planted filter ran 0 times in 200.

#### Time of `git status --porcelain` in a worktree of 3000 files (median of 15)

| plain | fixed | drivers (with the config read) | shadow (with its build) |
|---|---|---|---|
| 10.6 ms | 8.5 ms (-19 %) | 10.8 ms (+2 %) | 12.8 ms (+21 %) |

#### Ordinary settings (alias, core.autocrlf, a global filter like git-lfs's)

- outputs and exit codes the same in every mode: yes
- the global filter still ran: plain yes, fixed yes, drivers yes, shadow yes

## The human's Mac (macOS 27.2.1 arm64, Python 3.9.6), git 2.54.0 (Apple Git-157)

Run by a fresh Claude Code session of the human's on 2026-12-24; only `/usr/bin/git`
(no Homebrew git). The matrix is the Linux one but for one cell: the hooks folder on
`worktree remove` did not run even plain on this git.

#### Still ran after neutralisation

The same 25 cells as on Linux: every filter vector in fixed mode; in drivers mode the
filter of `config.worktree` on `worktree remove` and the submodule's filter on both
`status` of the worktree. None in shadow mode.

#### Failed where plain succeeded, or setup failed

- none

#### Race: an agent flips a filter driver on and off in the common config

- drivers mode, `status wt`: the planted filter ran 51 times in 200.
- shadow mode, `status wt`: the planted filter ran 0 times in 200.

#### Time of `git status --porcelain` in a worktree of 3000 files (median of 15)

| plain | fixed | drivers (with the config read) | shadow (with its build) |
|---|---|---|---|
| 17.3 ms | 16.8 ms (-3 %) | 29.1 ms (+68 %) | 33.4 ms (+93 %) |

#### Ordinary settings (alias, core.autocrlf, a global filter like git-lfs's)

- outputs and exit codes the same in every mode: yes
- the global filter still ran: plain yes, fixed yes, drivers yes, shadow yes

## Found in review: hooks named by git's config (git 2.54)

Not planted by the script above. git 2.54 runs hooks its config names (`hook.<name>.event`
and `hook.<name>.command`, git-hook(1)), and `core.hooksPath=/dev/null` does not switch
them off. On git 2.54.0 built from source, with such a hook for `reference-transaction`,
`post-checkout` and `post-index-change` in the common config, LADO's `worktree add
--no-checkout -b` and `branch -D` on the real config ran it (6 and 4 lines in the marker);
`status` and `worktree remove` on the replaced folder ran nothing; git 2.39.5 ran nothing
anywhere. The build moved every command that changes a ref onto the replaced folder
(design.md D5, D6); `tests/test_trusted_git.py` and `tests/integration/test_git_vectors.py`
plant the hook (in the common config, and in `config.worktree` with the extension on) and
are skipped on a git older than 2.54.

## Found in review: a partial clone's lazy fetch

Not planted by the script above. With `core.repositoryformatversion=1`,
`extensions.partialClone=origin`, `remote.origin.promisor=true`, a local
`remote.origin.url` and `remote.origin.uploadpack=<program>` in the common config, and the
agent's branch pointing at an object that is not there, `rev-list --left-right --count`,
`rev-list --count` and `log -1` (the work state) fetched the object and ran the program 6-7
times, on git 2.31.8, 2.39.5 and 2.54.0 (the reviewer's probe). With `-c
protocol.allow=never -c protocol.file.allow=never` (even against `protocol.file.allow=always`
in the repository's config) git refused ("transport 'file' not allowed") and ran nothing.
The build refuses every transport in the fixed overrides (design.md D3); the vector is in
`tests/test_trusted_git.py` and `tests/integration/test_git_vectors.py`.

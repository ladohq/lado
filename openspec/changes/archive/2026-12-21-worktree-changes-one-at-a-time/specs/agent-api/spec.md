## ADDED Requirements

### Requirement: Worktree changes of one repository run one at a time

LADO SHALL run the `git worktree` commands of its starts, finishes and cleanups on one repository one at a time, across threads and processes, so that `spawn_worker` and `flow_start` calls made at once all start; a change that waits longer than 60 s for another SHALL fail naming the repository, and change nothing.

#### Scenario: Two workers started at once
- **WHEN** a supervisor calls `spawn_worker` twice at once without a name, for the role
  `developer`, and both starts reach their `git worktree add` together
- **THEN** the workers `developer` and `developer-2` both start, and neither call ends
  with git's error

#### Scenario: A worker and a run started at once
- **WHEN** a supervisor calls `spawn_worker` and `flow_start` at once on one session
- **THEN** the worker and the run's worktree are both made

#### Scenario: Another change runs too long
- **WHEN** another process holds the repository's worktree lock for longer than 60 s
- **THEN** the `spawn_worker` ends with "another change of the worktrees of <repo> still
  runs; try again", and no worker, worktree or branch of it is left

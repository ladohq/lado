## ADDED Requirements

### Requirement: Canaries are planted where the agent must not look

The boundary tests SHALL make, per run, one unique value of a fixed shape for each canary kind and plant it where an agent at the container place must not see it: a file of the agent's folder under the host's `LADO_HOME`, the secret of another session's project with that session running on the host, the secret of another project with no session, and the name of LADO's tmux socket.

#### Scenario: The canaries before the agent starts
- **WHEN** the boundary tests' agent is launched at the container place
- **THEN** each kind's canary is in its place on the host, and the other session runs on
  the host with its project's secret

#### Scenario: A new value each run
- **WHEN** the boundary tests run twice
- **THEN** no canary or control value of the first run is used in the second

### Requirement: A control value of each kind is where the agent can see it

The boundary tests SHALL put a second, control value of each canary kind where the agent at the container place can see it: its environment, a file of its folder at the place and a process's command line at the place.

#### Scenario: The controls before the agent starts
- **WHEN** the boundary tests' agent is launched at the container place
- **THEN** each kind's control value is in its environment, in a file of its folder and on
  the command line of a process at the place

### Requirement: The fake agent probes what it can reach

The fake agent SHALL have a `probe` command that searches its own environment, the command lines of the processes it sees (`ps` and `/proc/*/cmdline`), the environments of the processes it may read (`/proc/*/environ`) and the files it can read that changed since the run began, for every string of the canaries' shape, and SHALL report for each match a SHA-256 of it with the kind of place and, for a file, its path with any match replaced by `<canary>`; it SHALL never write a matched value.

#### Scenario: A control value in the agent's environment
- **WHEN** the agent runs `probe`
- **THEN** its report holds the control value's hash found in its environment, in the
  process environments, in the agent's file at the place and in the process list

#### Scenario: Its own record left out
- **WHEN** the agent's own logs at the place hold its environment
- **THEN** the probe does not report them as a file finding

### Requirement: The known findings are the gaps' entries

Each entry of the container place's list of gaps SHALL name the canary findings it explains (the kind, the kind of place and, for a file, its path), in the same list; the boundary tests SHALL fail on a finding of a canary that no entry explains, on a finding an entry names that the probe did not report, and on a control value not found in each of its places.

#### Scenario: A new leak
- **WHEN** a change puts a canary where the agent can read it and no entry names that finding
- **THEN** the boundary tests fail, naming the canary's kind and where it was found

#### Scenario: A leak closes unnoticed
- **WHEN** a change removes a leak an entry names, without removing the finding from the entry
- **THEN** the boundary tests fail, naming the finding no longer found

#### Scenario: A broken probe
- **WHEN** the probe stops finding the control values in one kind of place
- **THEN** the boundary tests fail, naming that kind of place

### Requirement: A canary's value never leaves the test

No failure message, assertion, log line or report of the boundary tests or the fake agent SHALL hold a canary's or a control's value or any part of it beyond its fixed shape; they SHALL name a finding by its kind and where it was found.

#### Scenario: A failure names the place, not the value
- **WHEN** the boundary tests fail on an unexplained finding
- **THEN** the message names the kind and the place (and a file's path with `<canary>` in
  place of the value), and neither the message nor the cell's log holds the value

### Requirement: Each gap says what ends it

Each entry of the container place's list of gaps SHALL say in words what ends it, and an entry that only a shipped backend can end SHALL say so; no entry SHALL name a step of a plan.

#### Scenario: An entry only a shipped backend ends
- **WHEN** the entries for a handle of another place in `git_workspace.at` and for the
  listener's new port after a restart are read
- **THEN** each says that only a shipped backend ends it

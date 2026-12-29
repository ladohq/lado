# backend-contract Specification

## Purpose
What every way of running agents must do the same: one contract of cases for `ExecutionBackend` and `GitWorkspace`, run against the local backend and the tests' container backend; the fake agent at a place without LADO's home folder and tmux socket reaching `lado server` through the Agent API over TCP with its token; and what that place still lacks, listed as strict expected failures.

## Requirements

### Requirement: The same contract runs against every backend

The tests SHALL keep one set of contract cases for `ExecutionBackend` and `GitWorkspace` and SHALL run every case against the local backend under the marker `integration` and against the tests' container backend under the marker `container`, with the same case ids on both.

#### Scenario: What the contract covers
- **WHEN** the contract's cases are listed
- **THEN** they cover the start, alive, the agents' windows, launch, typed text, kill, the
  session's end, the terminal's bytes and size, its close, the attach command, the
  optional popup, the refusal of a plain path or a handle of another place, and the
  workspace's verbs

#### Scenario: The local backend
- **WHEN** the integration tests run
- **THEN** every contract case runs against tmux on the test's own socket and a git
  repository of the test, and passes

#### Scenario: The container backend
- **WHEN** the container tests run with Docker and LADO's image
- **THEN** every contract case runs against a Docker container of the run's prefix and
  passes, but the popup, which is refused by name as the interface says for a backend
  without one

#### Scenario: A case only one backend runs
- **WHEN** a case is added to the contract
- **THEN** it runs on both backends under the same id, without a second copy

### Requirement: An agent at a place without LADO's files reaches the server

The fake agent, launched through the seams at the tests' container place, where neither the host's `LADO_HOME` nor LADO's tmux socket exists, SHALL reach the test's `lado server` through the Agent API: its hooks recorded, its MCP calls answered, and messages the server delivers typed into it through the container backend.

#### Scenario: The agent starts in the container
- **WHEN** the fake agent's bundle is materialized into the container and its window started
- **THEN** its session-start hook is recorded by the server and the agent shows idle

#### Scenario: Its tools and its messages
- **WHEN** the agent calls `list_agents` and `send_message` to the human, and the server
  delivers a message to it
- **THEN** the calls are answered, the message to the human shows in the session's feed,
  and the delivered message reaches the agent's input

#### Scenario: LADO's paths are absent
- **WHEN** the test looks inside the agent's container
- **THEN** the host's `LADO_HOME` path, `~/.lado` and LADO's tmux socket do not exist there

### Requirement: What the second place lacks is listed and expected

Each thing the agent at the container place still lacks SHALL be a test of the container tests that asserts the wanted state and is marked as a strict expected failure, its reason naming what is missing and the change that ends it in words, never by a step number; a gap that starts to pass SHALL fail the run.

#### Scenario: A gap stays open
- **WHEN** the container tests run and the agent's environment still holds `LADO_HOME`
- **THEN** that gap's test is reported as an expected failure with its reason, and the run
  passes

#### Scenario: A gap closes unnoticed
- **WHEN** a change makes a gap's wanted state true without removing its entry
- **THEN** the run fails on that test's unexpected pass

### Requirement: The container agent reaches the Agent API over TCP with its token

The tests' container backend SHALL give the agent the address of a TCP listener the test's server opened, on the host's loopback where Docker Desktop runs and on the default bridge's gateway, read from Docker, on native Linux, and SHALL hand the launch's token to the agent only in a file of its folder, never on a command line or in `docker`'s arguments.

#### Scenario: Native Linux
- **WHEN** the container tests run on Linux with native Docker
- **THEN** the test's server listens on the bridge's gateway address Docker reports, and
  the agent in the container reaches it at that address

#### Scenario: Docker Desktop
- **WHEN** they run on Docker Desktop
- **THEN** the test's server listens on `127.0.0.1`, and the agent reaches it as
  `host.docker.internal`

#### Scenario: The token stays off command lines
- **WHEN** the agent's window is started in the container
- **THEN** no process of the host or the container shows the token in its arguments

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

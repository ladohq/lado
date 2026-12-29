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

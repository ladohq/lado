## MODIFIED Requirements

### Requirement: Agents get the variables of the outside folder

When the process that launches an agent has `LADO_ENV_DIR` set to an absolute path, or, in
`lado server`, the session's record names one, LADO SHALL, for each agent it launches (a
session's start, a resume, `spawn_worker`, a run's worker), read that folder anew and lay
its variables over the environment that `agent_env.resolve` gives (the login shell's, or
the starting process's with `LADO_AGENT_ENV=inherit`).

#### Scenario: A new file reaches the next agent
- **WHEN** a session runs and the human adds a file `NEW_KEY` to the folder, then a worker
  is spawned
- **THEN** the worker has `NEW_KEY` and the agents started before do not

#### Scenario: A worker started in the server
- **WHEN** a `server`-mode session was started with `LADO_ENV_DIR=/srv/vars`, `lado server`
  runs with `LADO_ENV_DIR=/srv/other`, and the supervisor calls `spawn_worker`
- **THEN** the worker gets the variables of `/srv/vars` and `LADO_ENV_DIR=/srv/vars`, and
  nothing of `/srv/other`

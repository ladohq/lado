# How agents talk

How LADO starts agents and moves messages, statuses and turns between them and the human,
with each agent CLI's facts checked by hand. Moved from AGENTS.md (LAD-82).

The server half of the hook and of `lado mcp` moves into `lado server`, and the client half
reaches it through the Agent API from a light entry of its own; the process model (the
mandatory server, the Agent API's socket, the session loop) is [agent-api.md](agent-api.md).

- An agent's environment (PATH, keys, variables) is the user's login shell's, as a new
  terminal sees it, the same whichever process starts the agent (`lado start`, the UI
  server, an agent's `spawn_worker`) and whoever started LADO's tmux server
  (`agent_env.layers`). For each launch (start, resume, spawn) LADO runs
  `$SHELL -ilc` with a dump of the environment, started from a terminal's few variables
  (`HOME`, `USER`, `LOGNAME`, `SHELL`, `TMPDIR`, `LANG`, `SSH_AUTH_SOCK`, and the `PATH` a
  login gives before the shell runs, `agent_env.base_path`) in a new session, no cache. That
  `PATH`: on macOS a fixed system one, which `/etc/profile`'s `path_helper` rebuilds; on
  Linux the `PATH` of `/etc/environment` (pam_env's simple form; one with a `$` is taken as
  a mistake, LADO's choice), else the login default
  `/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin`; on WSL (`agent_env.is_wsl`:
  its interop file or `/proc/version`) the same, plus `/usr/lib/wsl/lib`, never the Windows
  PATH (the human's decision; a folder the startup files add stays). `lado doctor` names
  where it came from, why the default, and on WSL that the Windows PATH is left out. The
  dump is JSON between markers, so what the startup files print does not matter; LADO waits for the end marker and the shell's exit, not for its output to
  close (a program the startup files leave in the background may hold it). No `$SHELL`, a
  failing shell or one slower than `agent_env.TIMEOUT` (10 s) stops the launch before
  anything starts, with the command and the end of its stderr; so does an agent CLI that is
  not on the resolved `PATH`.
  `LADO_AGENT_ENV=inherit` takes the environment of the process that starts the agent instead
  (the tests set it). From either, `TMUX`, `TMUX_PANE`, the shell's own `PWD`, `OLDPWD`,
  `SHLVL` and `_`, and a parent Claude Code's variables are dropped; the variables of the
  outside folder go over them, then LADO's secrets (the agent CLIs' login variables the
  human sets in Settings, `<LADO_HOME>/secrets/`, read as a project's secrets folder is:
  `agent_env.lado_secrets`), then the variables of the session's project, then LADO's
  variables, then the provider's (`agent_env.layers(project)`, merged by
  `agent_env.merge`, one function for every provider). A login comes whole from one layer:
  of the agent's provider's login variables (`Provider.login_variables`, given to `merge` as
  names), the highest of the first four layers that sets any gives those it sets, and none
  comes from a lower one, so a login shell's `ANTHROPIC_API_KEY` never beats a token saved
  in LADO's secrets by Claude Code's own order; each agent merges with its own provider's
  names (`runtime.agents_env`), so a worker of another CLI keeps a variable that is no login
  of its own. LADO's own git calls (`for_git`) do not get LADO's secrets. The project's
  variables (`lado project set`, docs/design/projects.md), its
  plain ones from lado.db and its secrets from their folder
  (`<LADO_HOME>/projects/<id>/secrets/`, `project_secrets.read`, the outside folder's reader
  with no link and no loose mode), are read anew at each start, resume and spawn by the
  process that launches
  (`runtime.agent_layers(project)`: the CLI, the UI server, or a supervisor's `lado mcp` for its
  `spawn_worker`, flow runs' workers and `start_session`), so an agent launched after a
  change gets it and a running one keeps its own; a session without a project gets none.
  Being in the base, they reach the kits' checks and `mcp_exec` as the outside folder's do.
  A stored project variable named as one LADO or the provider sets keeps LADO's value and is
  named in that launch's warnings (`project variable <name> of <id> not used: LADO sets
  <name> for <provider>`; `runtime._layer_warnings`); a secret cannot be one, as every such
  name is reserved. A file of the project's secrets folder not given, or the folder, is
  named in a start's and resume's warnings (`project secret <name> of <id> not used:
  <reason>`, `project secrets folder of <id> not used: <reason>`). Under
  `LADO_AGENT_ENV=inherit` an agent's `lado mcp` resolves from its own environment, which
  holds its project's values of its start: a variable or a secret unset since still reaches
  the workers it spawns (the outside folder has the same limit); the default `shell` is
  exact. A secret's value, like every variable's, goes only into the launch file `env.json`
  (600), never into a process's arguments or the tmux server's environment. The outside
  folder (`agent_env.outside`) is the one `LADO_ENV_DIR` names, an absolute path (LADO's
  image: `/run/secrets`), read anew at each launch, so the kits' checks (`${NAME}` of an MCP
  server, `_check_commands`) see it too: each regular file directly in it is a variable,
  its name the file's, its value the content with one trailing `\n` or `\r\n` dropped. A
  dotfile is passed over; a file in a subfolder, not regular, not a variable name, reserved
  (`agent_env.RESERVED`: the shell's identity, `PATH`, tmux's, and every `LADO_*`),
  unreadable, over `MAX_VALUE` (64 KiB) or not UTF-8 text without NUL is not applied and
  named with why, never with its content (`variable file <name> in <folder> not used:
  <reason>`), in a start's and resume's warnings (`runtime._layer_warnings`) and by `lado
  doctor` (`Variables from outside`: the names, never a value; the bug report has none). A
  name LADO or the provider sets for the launch keeps their value and is named in that
  launch's warnings, `spawn_worker`'s too (`LADO sets <name> for <provider>`). Unset,
  empty, missing or the null device (`agent_env.null_device`: a character device with
  `os.devnull`'s `st_rdev`, so compose's `/dev/null` bound at `/run/secrets` is one), there
  is no layer and no line; any other path that is no folder is named `not a folder`. In a
  container doctor's `[info]` for no secrets names how to give them. A launching process with `LADO_ENV_DIR` set gives
  it to the agent and its `lado mcp` among LADO's variables (`providers.agent_env`), so a
  supervisor's `spawn_worker` and `start_session` read the same folder, also when the login
  shell does not name it; in `lado server` a worker's comes from the session's record
  (`agent_env.setting`), never the server's own. `LADO_REPOS`, when set, goes the same way: a supervisor's
  `start_session` finds its project's repository and refuses a session inside `projects/`
  by LADO's workspace, not by one its login shell names or lacks (LAD-125). A tmux window starts with its server's environment, so the
  window runs `lado.agent_env <file> <argv>` (`interpreter.run_module`): it reads that environment from a file
  in the agent's config folder (`env.json`, mode 600 also when it was there before, removed
  once read; the one file under `LADO_HOME/agents/` that holds the values of a kit's MCP
  `env`, see `mcp_exec.py`; a Codex agent's `config.toml`, mode 600 too, holds what LADO
  carried of the user's Codex config, whose model providers may hold keys), keeps tmux's own `TERM`,
  `TERM_PROGRAM(_VERSION)`, `TMUX` and `TMUX_PANE`, and execs the agent's CLI, found on the
  resolved `PATH`. `lado doctor` shows the source and how long the shell takes (a warning
  above 2 s).
- Every launch gets its own token, `LADO_AGENT_TOKEN`, among LADO's variables
  (`providers.agent_env`, `lado.agent_token`): `v1.<key id>.<payload>.<mac>`, the payload
  the session, the agent and the launch (`agents.instance`), the mac an HMAC-SHA256 under
  LADO's key `LADO_HOME/agent-api/keys/<key id>` (600, folders 700, made by the first
  token; never rotated). The same launch always gets the same token. Like every variable
  it travels only in `env.json`: never in an argv, a hook command, a CLI's config file
  (`providers.base.mcp_server` leaves it out of the `lado` server's `env`; Codex names it in
  `env_vars`, as it names all of the agent's variables) or the tmux server's environment
  (`tmux.without_agent_vars` drops it, so a session or worker a supervisor's `lado mcp`
  starts never carries the supervisor's; under `LADO_AGENT_ENV=inherit` the worker's own
  wins over the inherited one). The CLIs pass it to their hooks and `lado mcp` with the
  rest of the agent's environment. `lado hook` (its server half, `agent_api`, before it
  reads the agent's row), `lado mcp`
  (its server half, `agent_api`, before it claims stdio and again in each later call that
  carries a token) and the login wait (before it prints or writes anything) check
  it against the session, agent and launch they act for (`agent_token.refusal`; the login
  wait: session and agent); each request names them and the Agent API's
  entry compares them with its token by the same rule (`agent_token.matches`). A token malformed, of another version, of a key that is gone,
  with a bad signature or of another launch is refused: nothing is done (the hook exits 0
  silently, `lado mcp` exits with `lado mcp: the agent's token is refused: <why>`, so
  Codex, whose `lado` server is required, does not start; the login wait prints `LADO
  refused this window: its agent token is not valid (<why>)` and starts no CLI), and one
  line goes to `hooks.log` (`<hook|mcp|login-wait> <session>/<agent>: agent token refused:
  <why>`) and one to the error journal (`<where>:token`), never the token. A key that is
  gone or cannot be read has an honest cause (`LADO_HOME/agent-api` removed, `~/.lado`
  restored from a copy or moved under running agents) and refuses every running agent at
  once: its `<why>` names the way out, restart the session (`lado stop`, then `lado
  start`), whose launches get a key they can read, a new one when there is none. No token is an agent launched by an earlier LADO, as after an update in
  place: it works as before, with one line per launch in `hooks.log` (`no agent token:
  launched by an earlier LADO, accepted until its next launch`; kept to one by a marker
  `token-missing` in the agent's config folder) and none in the journal. What the token
  proves is that LADO made it for that launch; every agent runs as LADO's user and can read
  another's environment, so it does not keep one agent from passing for another.
- While git servers are saved (`lado git-server`, `git_servers.py`), each agent's launch
  adds git's way to them among LADO's variables (`runtime._ours`): `GIT_CONFIG_KEY_<n>` and
  `GIT_CONFIG_VALUE_<n>` per server (an empty credential helper for its address, LADO's
  helper `lado.git_credential` by LADO's Python's absolute path, its ssh addresses
  rewritten to https), numbered after the `GIT_CONFIG_*` entries the layers already hold,
  and `GIT_CONFIG_COUNT` raised to cover them. They are in `LADO_LAUNCH_VARS`, with
  `LADO_GIT_CONFIG_BASE`, the layers' own count: `without_launch` gives that count back, so
  a worker spawned under `LADO_AGENT_ENV=inherit` gets the human's own entries and LADO's
  anew. With no server saved none is set, and the launch asks no `git --version`; with one,
  an agents' git older than 2.31 refuses the launch first (`_check_commands`). The list is
  read at each launch: a server added or removed reaches a running agent at its restart.
- A server with a commit author (`lado git-server author`) adds, after its own entries,
  six `includeIf.hasconfig:remote.*.url:<pattern>.path` entries (`git_servers.author_entries`:
  its address with or without a user, `git@<host>:*`, `git@<host>:*/**`, `ssh://git@<host>/**`
  and `ssh://git@<host>:22/**`) pointing to `<config folder>/git-authors/<server id>.gitconfig`,
  which the launch writes in `_ours` (`git_servers.author_files`: only `[user]` name and email,
  mode 600, by a rename) and which goes with the config folder. git includes it in a
  repository with a remote on the server, so one agent commits to each server's repositories
  as that server's author and elsewhere as before; the condition needs git 2.36
  (`GIT_AUTHOR_MIN`): while an author is set, an older agents' git refuses the launch
  (`_check_commands`). `GIT_AUTHOR_*`/`GIT_COMMITTER_*` of the agent's environment win over
  every config: the launch names each in its warnings (`_git_server_warnings`) while any LADO
  author is set. LADO's own git (`agent_env.for_git`) gets no author.
- LADO's own commit author and the session's project's (`lado.commit_authors`, lado.db)
  go as plain `user.name`/`user.email` entries of the same `GIT_CONFIG_*`: LADO's first,
  before every server's entries, the project's last (`git_servers.variables`' `lado` and
  `project`; the project is the session's, `sessions.project`, for its supervisor and
  workers alike). The later entry wins, so the order is project → server → LADO's → git's own
  config, and every one wins over git's system, global and the repository's own config. No
  file is written for them; they need git 2.31, refused at the launch otherwise
  (`commit_authors.check_git`, naming the command that clears the author).
- The GitLab CLI: `_ours` sets `GLAB_CONFIG_DIR=<config folder>/glab`, where
  `git_servers.glab_variables` writes `config.yml` whole at each launch (600 in a 700 folder,
  glab's demand), with one host entry per saved GitLab server and its token as a
  `PRIVATE-TOKEN` header from LADO's helper (`lado.git_credential … token`), read at each
  call: no token in the file, a replaced token works at once. `agent_env.merge` drops
  `GITLAB_VARIABLES` (`GITLAB_TOKEN`, `GITLAB_ACCESS_TOKEN`, `GITLAB_HOST`, `GITLAB_URI`,
  `GL_HOST`, `GLAB_CONFIG_DIR`, `GITLAB_API_HOST`, `GITLAB_REPO`) of every layer, as
  GitHub's; `GITLAB_URL` moves no request and stays. `OAUTH_TOKEN`, `CA_CERT` and
  `API_PROTOCOL`, which glab reads too, stay (other tools' as well; LADO's host entry wins for
  a saved host); glab sends `OAUTH_TOKEN` to a GitLab not in the list, so doctor names it.
- The repository's server and its tool (`runtime._repo_tool`, once per launch): the saved
  server of the session repository's `origin` (`git_servers.server_for`, ssh addresses too)
  and its kind's tool on the agents' PATH (`git_servers.tool_state`: `<tool> --version`, cut
  at 10 s, with a config folder of the call's own, as glab writes its configuration at any
  call). `_spec` adds `git_servers.tool_line` to the instructions after the container's lines,
  the same for every provider; `_git_server_warnings` adds `tool_warning` (missing, or older
  than the kind's `tool_oldest`) to the launch's warnings, and the agent starts. No saved
  server for the origin, or no origin: no line, no tool run.
- Each agent has a temporary folder of its own (LAD-247): all agents of a machine run as one
  user with one `/tmp`, where two agents' files of one name (a draft `pr.md`) met. At each
  launch `providers.base.make_temp_dir` makes `<parent>/lado-<uid>/<session>/<agent>`, each
  level 0700; `<parent>` is the `TMPDIR` of the agent's merged layers (login shell, outside
  folder, project), else `/tmp`, so a user's own `TMPDIR` is the parent and is named in no
  warning. A `lado-<uid>` that is a link, not a folder, or another user's refuses the launch
  before its window opens (`<path> is a link`, `<path> belongs to uid <n>`); the check is
  `providers.base.own_folder`, which `lado server` gives `/tmp/lado-<uid>`, the folder of
  the Agent API's socket ([agent-api.md](agent-api.md)). LADO gives the
  folder as `TMPDIR` among its own variables (`runtime._ours`), so it is in
  `LADO_LAUNCH_VARS` and a worker an agent spawns gets its own, not one inside its
  spawner's: `without_launch` drops it under `LADO_AGENT_ENV=inherit`, and the login shell
  starts from the caller's `SHELL_BASE` without it (`agent_env.from_shell`). That worker's
  parent is then the `TMPDIR` its shell's startup files export, else `/tmp` (or the tests'
  `LADO_TEMP_PARENT`, docs/testing.md). Each CLI
  honours `TMPDIR` for its commands' files; Claude Code keeps its own temporary root, where
  its scratchpad is, by `CLAUDE_CODE_TMPDIR` (else `/tmp/claude-<uid>`, one for all its
  agents), which `providers/claude.py` sets to the same folder (`AgentSpec.temp_dir`). Kilo
  and OpenCode ask before any tool reaches a folder outside the one they started in; their
  `external_directory` allows the folder (`<temp>/**`, the path as given: they match the
  path the tool gives, not resolved) in every mode, so they ask no outside-folder question
  for it, and the mode's rules for edits and commands apply there as in the working folder
  (LAD-328). The
  folder stays over a stop and a resume and goes with the agent's state
  (`remove_agent_state`: `finish_worker`, a spawn undone; `remove_session_state`: `lado
  forget`, the session's folder with it), found by a link `temp-dir` in its state folder.
  Every agent's instructions end with `runtime.TEMP_FILES`: temporary files in `$TMPDIR`,
  never at a fixed path in `/tmp`. It keeps agents from colliding by name; it is no security
  boundary, as every agent is the same user.
- A worker's instructions, in its own worktree (`runtime.WORKER_INSTRUCTIONS`) or a flow
  run's (`RUN_WORKER_INSTRUCTIONS`), tell it to commit its work on its branch by one shared
  sentence, `runtime.COMMIT_RULE`: a default its task can switch off, as an explicit
  instruction of the task (not to commit, to leave the branch as it is) wins over it
  (LAD-173). They go in the system prompt and the task comes as a message, so without the
  exception a model ranked the rule over a task's "Do not commit". Only this rule yields to
  the task; the report and a read-only role's limits do not. A worker that left its work
  uncommitted is refused by `lado finish` / `finish_worker` as always.
- An agent's status (busy / idle / background / waiting) comes from its hooks, never from
  screen scraping. Only the end of its process marks it `stopped`. A CLI command that leaves
  the conversation for another one in the same process (Claude Code's `/clear` and
  `/resume`) shows it as `starting` until the CLI is ready again; messages to it wait in the
  queue meanwhile and are typed in when it is `idle` again.
- Each hook event has a class (`providers/base.py`): it needs an answer (`NEEDS_ANSWER`)
  when the CLI waits for the hook and acts on what LADO's handling gives back, its printed
  output or the hook's end where LADO holds the CLI until it is ready; every other event is
  a notification (`NOTIFICATION`). The rule is one for every CLI, and an event the code
  does not settle needs an answer. `EVENT_CLASSES` gives each neutral event's class: the
  session and conversation starts (Claude Code's first turn waits there for LADO's MCP
  tools), `PROMPT_SUBMIT` (the CLI waits for its hook while the hook's client takes a
  read-only agent's git snapshot) and `TURN_END` (its output hands over the queue or
  "go on") need an answer, the rest are notifications, as LADO prints nothing for them. A provider refines it for its
  own events (`Provider.event_classes`): Claude Code's `StopFailure` and Codex's
  `Interrupt`, whose output the CLI ignores (`Event.output_ignored`), Codex's
  `SessionStart`, where LADO prints nothing and holds no first turn, and Kilo's and
  OpenCode's `tui.ready` and `tui.silent`, whose stdout the plugins drop, are
  notifications. `base.event_class(provider, native)` gives a native event's class and
  refuses one the provider does not have (`ValueError`). Every hook's argv carries it
  (`--class`); only the client acts on it, for its budget (below).
  Each CLI's events with their classes, limits and what the CLI does with the output:
  "Hook events by CLI" at the end of this document.
- The hook (`providers.base.hook_argv`) runs LADO's Python on its light entry,
  `lado.hook_entry <event> --session S --agent A --instance I --class C [--limit L]
  [--stop]`, which
  imports `agent_client` and the standard library only, never `lado.cli` (whose import was
  most of a hook's time; `tests/test_lazy_imports.py`). `--class` is the event's class and
  `--limit` the CLI's limit for the hook when it has one (`Provider.hook_limit`), for the
  client's budget; `--stop`, on the agent's stop (SESSION_END), tells the client to start
  no server for it. It runs as two halves, the same for every agent, role, kit and provider.
  The client half, `hook_entry.main` with `agent_client.py`, reads the CLI's event on stdin, takes
  a read-only agent's git fingerprint when its arguments ask for one, calls the server
  half, prints the answer and confirms the print; `agent_client` imports none of LADO's
  state (`lado.state`, `lado.runtime`, `lado.tmux`; `tests/test_lazy_imports.py`). The
  server half, `agent_api.py`, checks the agent token before any read of state, drops a
  hook of an earlier launch or with `lado.db` gone, parses the event, runs its waits
  (`hooks.prepare`: the session start's wait for LADO's MCP server, a fingerprint without the
  client's snapshot), then `hooks.handle` in one transaction (`state.transaction`: its
  writes commit together, typing into tmux and the agent's files follow the commit, and a
  death before it keeps none of them) and returns the answer (`hook_event`); after the print it marks what the answer handed
  over printed, or logs a failure of the client and leaves those messages to be typed in
  (`hook_done`). Both calls go through `agent_client.hook_event` and `hook_done` to `lado
  server` over the Agent API's socket (the launch gives the agent its address,
  `LADO_AGENT_API_ADDRESS`, and its launch's queue folder `LADO_AGENT_API_QUEUE`; an agent
  without the address, left running by an upgrade outside `lado update` after an older LADO
  ran its hooks in its own process, writes one line per hook event to `hooks.log` saying to
  restart its session, and nothing else: agent-api.md, "An older launch"; its budgets
  per class, refusals and log lines: [agent-api.md](agent-api.md), "The client as built";
  what waits in the queue while the server cannot be reached: "The on-disk queue" there; a
  hook or `lado mcp` that finds no server listening starts the one of its `LADO_HOME`
  once, within its budget: "The start on demand" there). A read-only agent's hooks of its
  turn's start and end (its provider's natives of `PROMPT_SUBMIT` and `TURN_END`) end with
  `--read-only <its folder> <the session's repository>`: the client takes the fingerprint with them
  before it calls the server, so a read-only agent is `busy` only after it, and hands it,
  or why it failed, to the server, which takes none of its own. The arguments reach the
  hook through Claude Code's and Codex's hook commands and Kilo's and OpenCode's plugin
  options unchanged. A hook of an agent launched by an earlier LADO, `lado.cli hook <event>`
  without `--class` (and without `--read-only`), runs the same entry through `lado.cli`
  until the session restarts: the server takes a read-only agent's fingerprint itself from
  its row, and `lado stop` and `lado start` write the new argv. The way back to an earlier
  release stops the session first: an earlier LADO has no `lado.hook_entry`, and its
  `lado hook` refuses `--class` (usage, exit 2); Claude Code drops a prompt whose turn-start
  hook exits 2.
- `background`: the agent's turn ended while work it started still runs. A provider says so
  on its `TURN_END` (`Event.background`), and only there `hooks._idle` sets `background`
  instead of `idle`. It takes input exactly as `idle`: every check that decides a hand-over,
  a planned resume, a requeue or a failure's wait asks `state.ACCEPTS_INPUT` (`(idle,
  background)`), through `state.accepts_input` or its SQL form `state.ACCEPTS_INPUT_SQL`,
  never `idle` alone (a guard test in `tests/test_state.py`; `web/src/status.test.ts` for
  the UI, which reloads a worker's git state when it leaves busy). Where this section says
  an idle agent gets its queue or its resume, a `background` one does too. `state.working_agents`
  counts it as working, with busy and starting; it is no "needs you" and has no
  `status_reason`. After a wait that began in `background` (its latest `status` event
  before the wait, with no `spawned` event after it), the awaited `RESUMED` returns it to
  `background`, else to `busy` (`state.resume`, read from the events, no column). Claude
  Code: its `Stop` and `StopFailure` list the session's background tasks,
  `background_tasks`; a `running` or `pending` one is background work (seen live with
  2.1.295, `pending` only read in the binary; `providers/claude.py`). The list can be
  stale: a task killed in `/tasks` stays `running` with no hook after it, so the agent
  stays `background` until its next turn's end, which any message to it brings; no timer
  ends it (it would end an honest long `make check` too). Kilo and OpenCode never set it:
  OpenCode's task tool waits for its subagent (background subagents are its experimental
  `OPENCODE_EXPERIMENTAL_BACKGROUND_SUBAGENTS`), Kilo is not checked. Codex
  CLI never sets it either: its `Stop` (0.162) says nothing of work still running, though
  it can move a shell command to a background terminal, and LADO switches its subagents off
  (BACKLOG.md): both of Codex's versions of them, `features.multi_agent = false` the first,
  `agents.enabled = false` the second, which newer OpenAI models turn on through their
  metadata over the features (its `wait_agent`, "Waiting for agents", held a turn open, so
  the agent got no messages, LAD-167), and `features.multi_agent_v2 = false`, which Codex
  checks before `agents.enabled`.
- A turn that ends on an error is a turn's end: the provider's `TURN_END` carries
  `Event.error` (one short line), the agent is `idle` (or `background`) and gets its queue
  as after any turn, a `turn_error` event keeps the error (`lado log`), and
  `runtime.turn_failed` tells the supervisor in one line from `lado` (`turn of <agent>
  ended on an error: <error>; it is idle`, or `it is background: work it started still
  runs, and it takes messages`), or the human when it is the supervisor's turn. An error the provider says passes
  by itself (`Event.transient`) is told to no one at first: LADO resumes the agent.
  `state.schedule_resume` plans the n-th resume in a row `RESUME_DELAYS[n-1]` seconds
  later (30, 120, 480; `LADO_RESUME_DELAYS` replaces them, and their count is the number of
  resumes) in `agents.resume_at`; when it is due and the agent is idle, `runtime.sweep`
  (hooks or the session loop) queues one message from `lado`, `your turn ended on a
  temporary API error (<error>); continue where you left off (resume <n> of <N>)`, and
  drops the plan in the same transaction (`state.take_resume`); the message goes through
  the queue as any other. Any other status drops a planned resume (`state._set_status`):
  busy, the agent goes on anyway (a message, the human's input, its queue at the turn's
  end); waiting or starting (a dialog, failed messages, `/clear`), the human acts on it
  already, so dropping it is no silent drop, and it was told to no one, so it leaves the count of
  `agents.resumes`; an error while a resume is planned leaves the plan (`schedule_resume`): `after
  <N> resumes` follows N told ones. A transient error after the last resume goes
  to the lead as above, with `after <N> resumes`. Every turn's end that plans no resume (as
  usual, a permanent error, the resumes spent) sets the count back to 0. Claude Code's
  transient types are `overloaded`, `server_error` and `unknown` (also the machine's
  sleep; `claude.TRANSIENT`); Kilo and OpenCode mark no error transient: which errors reach
  `session.error` is not checked (LAD-361). Claude Code runs `StopFailure`
  instead of `Stop` then (API errors: rate_limit, overloaded, authentication_failed,
  billing_error, server_error, also the machine's sleep, max_output_tokens, unknown) and
  ignores its output (`Event.output_ignored`: the queue is typed in, not printed); read in
  the binary of 2.1.291, not triggered by hand. Kilo 7.8.3 and OpenCode 1.18.34 publish
  `session.error`, then `session.idle` of the same session (read in their bundles); the
  plugin passes the error's name (and an `APIError`'s message and status) with that idle, drops it at
  `session.compacted` (a context overflow the CLI compacts its way out of ends no turn),
  and `MessageAbortedError` (the human's Esc) is no error. A request larger than the context
  never reaches `session.idle` on OpenCode 1.18.35: it compacts and resends without end, the
  compaction's own small request succeeding each round. So the plugin counts
  `ContextOverflowError`s in a row per session, a new prompt or a step of the turn (not of a
  compaction, whose message has `summary: true`) starting the count again, and at the third
  marks that error `stopped` with the count, the server's text as it came,
  and calls `client.session.abort`, whose
  `MessageAbortedError` does not replace it. Any turn that ends on an error gives two
  `session.idle` 20 ms apart (a server's 500 and an abort alike, on both CLIs): the first ends
  the turn on that error, and any more before the next prompt end no turn, or the second would
  pass as a clean end and decide the reply check. LADO's words of such a turn live in
  `opencode_family.turn_error` alone, before the server's, as an error is cut to one short line:
  a stopped turn's, with the server's text alone in `Event.details`, and a server's own refusal
  (`exceed_context_size_error`, LM Studio's HTTP 400, which both CLIs report as `UnknownError`
  and no overflow count sees: that turn ends at once), with the CLI's whole text there. Any other
  error past `base.ERROR_LIMIT` keeps its
  whole text in `Event.details`, which `turn_failed` puts in the message's body; checked in the TUI of OpenCode 1.18.35 and Kilo
  7.8.8 on a server of a small context, 6 and 7 requests to the idle. A model provider's refusal,
  any 4xx but a 408 (`base.is_refusal`), reads in LADO's words with the status and the
  server's first line (`base.refusal_line`: `base.REFUSALS` for 401, 402, 403, 429, a 400 that
  names an API key as a refused key, as cloud.ru answers a wrong key, else `refused the request`),
  its whole text in `Event.details`, and is never transient; LADO's words of a context too small
  come first (`base.context_line`, on all three CLIs): a turn of OpenCode or Kilo by the plugin's `status`, a Claude agent on a server by
  `last_assistant_message` of `StopFailure` (`claude.REFUSED`, as 2.1.295 calls a 402 `unknown`; the
  launch's model server, `HookLaunch.server`: the hook's `LADO_MODEL_SERVER` in the agent's process,
  checked by smoke, the launch's settings in `lado server`). Of the 4xx from 400 to 451 two differ there: a
  413 has `error_details`, `request_too_large: 413 <body>`, and a 404 the kind `model_not_found` with
  Claude Code's own words, no field holding the server's text, which stand in the line. A Claude agent
  on a built-in model keeps its words. `rate_limit` stays permanent: a short limit and a spent
  quota cannot be told apart, so no resume follows a 429 and the lead or the human decides. The
  words stand before the first colon, what `lado stats` counts as the error's kind. `base.without_keys`
  takes the launch's keys out of an error before any cut, as half a key would pass a later
  replacement: each `LADO_MODEL_KEY_*` of the hook's environment where its server half runs in the
  agent's process, the kept key of every model server in `lado server`
  ([agent-api.md](agent-api.md), "Hook events in the server"). Measured on a fake server, requests of a turn (Claude Code
  with its own default of 10 repeats by `claude -p`; OpenCode 1.18.35, Kilo 7.8.8, about 70 s on a
  429 with no `Retry-After`): on a 401 OpenCode 2, Kilo 1, Claude Code 11 in 179 s; on a 429
  OpenCode 9, Kilo 6, Claude Code 11. `Retry-After` stretches these: OpenCode and Kilo wait what it
  names, 100 and 101 s at 20 s; at 600 s both were still `busy` after 150 s with nothing in the chat
  (by that proportion about 50 minutes, not measured), and LADO does not see the wait. A Claude
  agent on a server has `CLAUDE_CODE_MAX_RETRIES` 7: its TUI then sends 8 requests of the turn on a
  429, in 72 s with no `Retry-After`, 160 s at 20 s, and one at 600 s, where it gives up at once; 10
  on a 401, in 149 s; and as many again for the session's title, a
  request with no tools, that goes on a few seconds past the turn's end. Claude Code runs no hook when
  the human interrupts a turn with Esc, while text streams, while a tool runs or on a
  permission dialog (checked by hand with 2.1.292): the agent stays `busy`, or `waiting`
  after a `PermissionRequest`, until the human's next prompt in its window, whose `Stop`
  ends the turn and hands over the queue. A late end of an earlier turn changes
  none of this: it is ignored (Notes, finding 2), so an agent whose newer turn ends with no
  hook stays `busy` until its next prompt, as without the rule. Codex CLI 0.162 runs no hook at all
  for a turn that ends on a model or API error. An agent on a built-in model stays `busy`.
  For one on a server each pass of the session loop asks
  `Provider.failed_turn` (`runtime.check_turns`, busy agents only): Codex's reads what is new in
  the agent's newest `sessions/**/rollout-*.jsonl`, whole lines from the offset in
  `<home>/journal-offset`, kept there so that a restarted loop tells nothing twice. A
  `task_complete` with an `error` and no later `task_started` is a `TURN_END` through
  `hooks.handle`, the one path of a hook's, with `output_ignored`, as no hook prints it. A 4xx but
  408 reads in LADO's words (`base.refusal_line`), any 5xx and `server_overloaded` are temporary,
  anything else its message. A 400 whose body is no JSON object has no status in the journal
  (`other`, which is more than a 400): `Codex CLI's turn ended on an error`, then the text. The loop has no variable of the key: it gives
  the kept one (`base.without_keys(text, keys)`) before everything from `, url: ` or `, cf-ray: `
  on is cut. This reverses the decision of 2026-10-09 for these agents alone; the smoke holds the
  journal's format. The
  human's Esc, and a refused approval, run `Interrupt` and no `Stop`: a turn's end whose
  output Codex ignores (`output_ignored`, read in its source), so the queue is typed in, and
  a refused approval ends the wait at once.
- An agent's model and effort (`agents.model`, `effort`, schema 36) each have a source and
  a detail: `cli`, the CLI's own choice (its default or its own settings), `cli-config`,
  the user's config of the CLI that LADO carries into the agent, with the detail
  `profile <name>` when a profile gave it, `session`, the session's model ("chosen for
  the session"), `default`, its CLI's default of Settings → Agent CLIs ("default in Settings"), or
  `cli-changed`, another model its CLI named after the launch ("changed in the agent CLI").
  Later ways of choosing a model add tokens, not
  columns; `state.source_words` holds the words the API and the UI show for each, and an
  unknown token is shown as itself. A launch says what it set up (`Launch.model`, `effort`),
  which `runtime` records before the window opens (`state.set_model`): Codex's carried
  `model` and `model_reasoning_effort`, the chosen profile's before the top level's, as
  Codex reads them, and the session's model. In a trusted folder the repository's
  `.codex/config.toml` wins over a Codex agent's config.toml, and `-m` over both (Codex CLI
  0.162.0): so a Codex agent whose config names a model, LADO's or the carried one, also gets
  it as `-m`, and one with none runs on the repository's, which its launch records from the
  nearest `.codex/config.toml` up to the project root (a worktree's own) as `cli` with the
  detail `the repository's .codex/config.toml`. A session keeps its model as a power table
  (`sessions.power`, schema 37: rows `light`, `normal` and `heavy`, all the same for now, each a
  CLI and a model: built-in, external by a saved model's id with copies for the words after its
  removal, or `""` for the CLI's own settings; a stored text that is no table reads as
  `PowerTable.unreadable()`, which lists as any session and refuses a resume that keeps it).
  `model_settings.start_model`, read at each launch, says what an agent starts on: its CLI's row,
  else its CLI's default of Settings → Agent CLIs (`cli_defaults`), else nothing; a session that chose
  nothing keeps nothing, so a default changed later reaches the next resume and worker. Its name
  goes in `AgentSpec.model`, with `model_source`, which the provider applies its own way (Claude
  Code `--model`, Codex `model` at the top level and in the carried profile of its
  config.toml and `-m`, the OpenCode family `model` in its config content and `--model`, the only one that
  beats Kilo's remembered `/model` pick, the fake agent
  `FAKE_AGENT_MODEL`) and returns as `Launch.model` with that source, so a Kilo
  agent shows it also while its plugin names none. Both family CLIs remember the last `/model`
  pick in `<state>/<cli>/model.json`, read by every run: each of their agents has its own
  `XDG_STATE_HOME`, `LADO_HOME/agent-state/<session>/<agent>` (seeded by the family's
  `write_launch`, `OpenCodeFamily.seed_state`), so an
  agent's pick of a server, a provider only its config has, stays out of the user's file, which
  LADO only reads. A new folder starts from a copy of that file without LADO's servers, and of
  the user's TUI settings, `kv.json`, as they are, each file when the folder lacks it. The
  variable moves `state` alone, logins stay; the agent's tools see it, and its prompt history and
  `locks` live there too. It is apart from the config folder: it outlasts a stop and a resume, and
  goes with the worker or the session. A CLI whose models on a server sit beside its
  own (`Provider.external_whole_process` false, the OpenCode family) gets every model ticked for it in
  `AgentSpec.servers` (`model_settings.agent_servers`), whatever it starts on: one OpenAI-compatible
  provider per server, `lado-<server id>`, so a rename changes nothing, labelled `LADO · <server>`,
  its key named as `{env:LADO_MODEL_KEY_<ID>}` and given only in `Launch.env`; a name or id that
  holds `{env:` or `{file:` is left out with a warning, as the CLI would expand it. Each server of
  the config is asked for its models' context at each start, resume and spawn, all at once within
  `model_servers.LIMIT_TIMEOUT` (`ServerEntry.limits`): nothing is stored, so a reloaded model is
  read anew, and a silent server only leaves its models with no limit. A known context goes in
  as `limit: {context, output}`, both always, as OpenCode refuses one without `output`; `output`
  is at most a quarter of the context, when none is reported 8192, or 32000 on a context of 131072
  or more: the CLIs' own default, so reading a cloud provider's context cuts no long answer. Below
  `Provider.min_context` the start warns, and goes on; so does an unknown context on a server
  outside the human's machine and network (`model_servers.in_network`: the hosts of the rule of a
  key over plain http, and a name with no dot or ending in `.local`, `.lan`, `.internal` or
  `.home.arpa`), where a late compaction costs money. An OpenCode agent on a server's model also gets npm's
  `fetch_retries=0` and `fetch_timeout=5000` (`OpenCodeProvider.server_env`) while
  `@opencode-ai/plugin` is not in OpenCode's config folder: any `plugin` entry makes it wait for
  that install, 72 s with outside traffic refused, 2 s with these or with the package there. LADO's
  plugin imports nothing from it. They reach what the agent runs in its shell too. Claude Code and
  Codex hold one model per process and get none of it: the server of their start model alone,
  with that model. A Codex agent on one gets in its own `config.toml`, over what was carried, a
  provider `lado-<server id>` with `wire_api = "responses"` and `env_key` (none for a server with
  no key, and then no `Authorization` goes out, also with `OPENAI_API_KEY` set), `model_provider`
  and `model` at the top level and in a carried profile, `web_search = "disabled"`, no carried
  effort, `model_context_window` and `model_auto_compact_token_limit` (the context less
  `Limit.output_room`) for a known context, and `model_catalog_json`: a `models.json` of its one
  model, made at launch from the last entry of `codex debug models --bundled` with no `tool_mode`,
  everything that adds a tool or a parameter off. A list that cannot be made warns, and `/model`
  then shows OpenAI's models. No `auth.json` is linked or written (`first_hook_blocker`), and
  `launched_on` reads the provider back. A server of a type the CLI refuses
  (`Provider.refuses_server`, `model_servers.suiting`: Codex on LM Studio, whose Responses API drops
  the type `namespace` of its MCP tools) is refused with no request
  (`model_settings.check_launch`). A start or resume checks the supervisor's model
  (`check_start`, by the probe of saving a model, within its timeout), and `spawn_worker` its
  worker's in the same way (`runtime._worker_start`), before anything of the worker exists; a
  worker with no model asks nothing. A worker takes a model by name (`spawn_worker(model=…)`, from
  `list_models`, which asks no server): the name picks its CLI (`model_settings.worker_start`),
  the source is `supervisor`, the session's table does not change, and nothing keeps the choice
  past that spawn. `""` is the CLI's own settings. An agent of another CLI (a worker
  spawned with another provider and no `model`) takes its own CLI's default; with none it gets no
  model: its
  record has no name, the source `cli`
  and the detail `the session's model <model> is for <CLI>`, and its launch warns, as
  `spawn_worker` returns and loop.log keeps its launch warnings. The agents' rows go at a stop, so
  an event `start_model`, written when the model changed, holds what the supervisor last started
  on: a resume compares it to say a default moved the model. In inherit mode
  (`LADO_AGENT_ENV=inherit`) a worker starts from its spawner's `lado mcp`, whose environment holds
  the spawner's launch: every launch names in `LADO_LAUNCH_VARS` what it set and what its CLI gives
  the processes it starts (`Launch.cli_env`: Claude Code hands the `env` of its settings to `lado
  mcp` too, 2.1.295), and `agent_env.without_launch` drops those, so neither a config, a key nor a
  server's address reaches a worker. A blanked variable goes with them: in this mode a worker of a
  supervisor on a server has no `ANTHROPIC_API_KEY` of the human's, and a built-in one that needs it
  is refused for its login. Then the events name it
  (`Event.model`, `effort`), recorded by `hooks.handle` first (`state.report_model`): every
  Codex hook's input has `model` and none the effort (0.162.0, its hook input schemas);
  Claude Code's SessionStart has `model` in the interactive mode LADO runs, at a start,
  compaction, `/clear` and resume, not in `claude -p`, and no hook gave the effort (2.1.295,
  checked by hand), so a `/model` typed in its terminal shows at the next SessionStart; the
  OpenCode family's plugin sends with `chat.message` the user message's model
  (`providerID/modelID`) and its `variant` as the effort, none when the model runs its
  default variant, so the effort goes back to the CLI's default (OpenCode 1.18.35, read in its
  bundle; Kilo runs the same plugin interface, its bundle not read: without a model in its
  message a Kilo agent shows the CLI's default with no name). A name equal to the one the
  agent has writes nothing, so a hook in every turn adds nothing to the change journal; a
  different one replaces it, and a source other than `cli` becomes `cli` with no detail:
  the CLI runs another model than the one chosen. Two names keep the source and the
  detail: the first one an agent with none gets (so the other CLI's note stays), and one
  the provider's `same_model` says is the chosen one's (Claude Code names the full model of
  an alias: `opus` → `claude-opus-5-5`; `best` and `opusplan` any of Claude's). LADO never reads the terminal for it and
  asks no model API.
- An agent whose process ends by itself goes through one transition, `runtime.agent_ended`
  (`state.agent_ended`, one conditional transaction): its session-end hook (`SESSION_END`,
  "its CLI exited") and the session loop's window check ("its window closed without a
  session-end hook") call it, nothing else marks an agent stopped by its end. It changes
  nothing and tells no one for an agent that is gone or stopped already; else the agent is
  `stopped` with an `ended` event for why (`runtime.status_reason` reads it: `lado ls`,
  `list_agents`, the UI's `AgentInfo.status_reason`), its `pending` and `sent` messages
  are `dropped` with one line from `lado` to each sender (`message #<id> to <agent> not
  delivered: <agent> stopped (<why>): <summary>`; LADO's own to the supervisor), its open
  questions are `closed`, and new messages to it are refused. The supervisor gets the way
  out for a worker: `finish_worker(name=...)` (with `discard=true` when the finish would be
  refused), then `spawn_worker(run=...)` for a run's worker; the human, for the
  supervisor: `lado stop <s>`, then `lado start <repo> --name <s>` (in the body). Its
  window is gone, as before (keeping a crashed agent's output: LAD-365). LADO ending an
  agent itself writes that first and kills second, so the dying agent's session-end hook
  finds it gone or stopped and tells no one: `close_worker` (finish, a run's end or cancel)
  forgets the worker before it kills its window, `stop_session` (`lado stop`, `--all`,
  `lado update`) marks the session stopped before it kills its tmux session (only the
  migration path of an older lado.db kills first: its agents' hooks cannot write to it).
- On macOS an agent runs in the audit session of LADO's tmux server, its parent (not of
  the client, and its environment does not change it), and only the graphical audit
  session opens the login keychain, where Claude Code keeps its login. The server is born
  in the audit session of the process whose `new-session` finds no server on the socket.
  So before each attempt of `runtime.start_session`'s `new-session` (start and resume, the
  hook `gui_session.ensure_server`), a process outside the graphical session (`lado start`
  or `lado ui` over ssh, `lado update` resuming from ssh) with someone logged in to it and
  no server on the socket has launchd start the server in `gui/<uid>`; its agents can read
  the keychain. Linux and the graphical session start it as before; a launchd failure is
  a warning and the server starts here. A server that runs already is never restarted
  (the human's decision): once an agent's window is there (start, resume, spawn), an agent
  whose provider needs the keychain (`Provider.keychain_login`: Claude Code on a Mac
  without `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`,
  `CLAUDE_CODE_USE_BEDROCK` or `CLAUDE_CODE_USE_VERTEX` in its environment; the others
  never) gets a warning when the server runs outside the graphical session (`OUTSIDE_GUI`:
  `lado stop --all`, then start again) or nobody is logged in (`NO_GUI`), told whoever
  starts it as a blocker's reason is (`Started.warnings`, `spawn_worker`'s warnings,
  `loop.log`); the agent runs anyway. `lado doctor` (Graphical session), the system panel
  (`SystemInfo.gui_session`) and the update's plan (`agents_note`) say the same.
- Claude Code's "trust this folder?" in a repo it does not trust is answered by LADO ahead:
  `first_hook_blocker` records the trust of the repo's main root in Claude Code's global
  config (`claude.edit_config`) and returns a `note`, written to `loop.log` once and told
  nobody (LAD-163: LADO's own write is no problem), and nothing holds the agent. Only when
  that fails does the agent wait for the
  question, the reason saying why LADO could not record it. For an agent whose environment
  logs Claude Code in, or whose login it cannot read (`login_status` not `no`: an unknown
  login holds no agent), it also records Claude Code's first run
  (`hasCompletedOnboarding`, else the theme screen holds it) and approves the
  `ANTHROPIC_API_KEY` LADO gives it (its last 20 characters in
  `customApiKeyResponses.approved`, else "Detected a custom API key" holds it): one write
  and one note each, never any part of the key; a key the human rejected there is left,
  and the agent waits with a reason saying so.
- Two more Claude Code screens before the first hook (all seven `--permission-mode`s
  checked on a clean config with 2.1.295, LAD-163) are answered by the agent's own
  `--settings` file, with no write to a shared one: `enableAllProjectMcpServers: true`
  always ("New MCP server found in this project" for a repository's `.mcp.json`: its servers
  are taken, as for a human who trusts the folder) and `skipDangerousModePermissionPrompt:
  true` in `bypassPermissions` only (its warning screen). Auto mode's notice holds nothing.
- An agent of any provider still `starting` with no hook since its launch (`seen_at` 0)
  `Provider.start_silence` after it (30 s; 45 s for OpenCode and Kilo, past the 30 s their
  server plugin counts from its own init, 3 to 5 s after the launch; its window mark,
  `window_at`; a waiting window marks it anew when it starts the CLI) is held by a screen LADO
  does not know: the session
  loop's pass (`runtime.check_starts`) makes it `waiting` with a `blocked` event, `Waiting
  for an answer in its terminal: no sign from it <limit> s after its start. Open its terminal.`,
  in the same transaction as the look (`state.block_unheard`: a hook that came meanwhile
  wins), logged once. Its first hook ends the wait: its session start as for any start
  blocker, any other first hook (`state.seen` says it is the first) by
  `runtime.heard_at_start`, which puts it back to `starting`. A slow CLI past its limit is
  `waiting` for a moment and clears by itself.
- A Claude agent on a model server (`claude.py`, checked by hand on 2.1.295 against a fake server
  with every other way out refused) has that server in its own `--settings`, not in its
  environment: flag settings beat the environment and the user's and the repository's settings, and
  `ANTHROPIC_BASE_URL` alone sent the human's login, sent `ANTHROPIC_API_KEY` beside the server's
  token, and lost to a base URL in `~/.claude/settings.json`. So the settings hold the server's root
  (`ServerEntry.root`: Claude Code adds `/v1/messages`, the `/v1` of `base_url` would double),
  `availableModels` and `ANTHROPIC_DEFAULT_MODEL` and `ANTHROPIC_SMALL_FAST_MODEL` with the model,
  so that `/model` shows Default and the model and a subagent's `model: haiku` falls back to it;
  `SERVER_BLANKS` as empty values (`ANTHROPIC_UNIX_SOCKET`, on which an empty value in the settings
  does nothing, goes empty in the launch's environment); `SERVER_SWITCHES`; for a known context `CLAUDE_CODE_MAX_CONTEXT_TOKENS` and
  `CLAUDE_CODE_MAX_OUTPUT_TOKENS` (`Limit.output_room`, at most `claude.SERVER_OUTPUT`, 16384: it asks
  for 32000 by itself, over a 64K context with a prompt of 45K, and retries for hours what the server
  ends, and on a context of 131072 its request at a compaction passed the context with 32000) and,
  where that cuts the output, `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, the context less the output, read by
  2.1.319 and not by 2.1.295; `CLAUDE_CODE_EFFORT_LEVEL` `auto` of
  `SERVER_SWITCHES` names no effort, where `effortLevel` in `--settings` loses to the user's; `permissions.allow` with
  `mcp__lado__*`, as auto mode's classifier, in a `defaultMode` of the user's settings too, asks the
  same model, and one of no usable answer has LADO's tools blocked at every try; `apiKeyHelper: printenv LADO_MODEL_KEY_<ID>`, whose output goes out in both `x-api-key`
  and `Authorization`, or `echo no-key`, as with no credential at all the login goes out. The file
  holds no secret and is rewritten at each launch. The launch's `LADO_MODEL_SERVER` tells the
  provider it needs no login, as `claude auth status` reads no `--settings`: `needs_login`,
  `keychain_login` and `first_hook_blocker` go by it; `runtime.check_login`, which runs before the
  launch, goes by a `start.server` on a CLI of one model per process, and so does the launch
  window's `login_missing` (`server/launch.py`), on the CLI's default model. The model's id says
  no server, and may be a built-in model's too, so `Provider.launched_on` reads the agent's server
  from its settings for its card, `lado ls` and `list_agents`: while it runs, as they go with it.
  The first run is recorded as for any agent. A `system` message ends `messages`, and `thinking` and `output_config` stay in the
  body: only a real server tells whether it takes them.
- A Codex agent's own Codex home (its config folder, `CODEX_HOME`) is settled so that no
  screen holds it: its config.toml trusts the repository's main root (`trust_level =
  "trusted"` for its real path, which covers a worker's worktree) unless the user's Codex
  config has an entry Codex goes by for the folder, carried as it is (`untrusted` too);
  trusts the repository's own hooks (`.codex/hooks.json` and `.codex/config.toml`'s, from
  the project root down) by Codex's hashes, as a human who trusts the folder takes them, a
  hook the user disabled staying disabled; switches plugins off (`features.plugins =
  false`: Codex would clone its catalogue into each new home at its start); and keeps the
  login in the file (`cli_auth_credentials_store = "file"`). Its login is settled by
  `first_hook_blocker` (`codex._settle_login`), before its status is read in that home:
  `auth.json` becomes a symbolic link to the user's (`$CODEX_HOME/auth.json` of the agent's
  environment, else `~/.codex/auth.json`, kept by `render` in the agent's folder as
  `user-codex-home` for the waiting window, whose `CODEX_HOME` is the agent's), also before
  that file exists; Codex writes it in place and re-reads it before a refresh, so one
  refresh serves every agent and the user's own Codex (0.162.0, checked on a ChatGPT login:
  three agents refreshing at once). With `OPENAI_API_KEY` in the agent's environment and no
  `CODEX_ACCESS_TOKEN` (which Codex reads itself, before its file) it is a file of the
  agent's own instead, mode 600, holding the key as `codex login --with-api-key` writes it:
  Codex's TUI does not read the variable. Each write is a `note`; one LADO cannot make is a
  `warning`, which says that an agent whose model needs a login then waits for one (its
  status, read in its own home, finds none) until it starts again with its folder
  writable. Nothing is written into the user's Codex home.
- A Codex agent on Linux in any mode but `bypassPermissions` would otherwise stand in
  Needs you at its first shell command where Codex's sandbox cannot start: it runs
  commands through bubblewrap, which needs an unprivileged user namespace, and Docker's
  seccomp refuses one in a container (LAD-151; Codex 0.162's way without bubblewrap
  refuses too), so Codex asks "retry without sandbox?". Before each launch (start, resume,
  worker) LADO asks Codex itself, `codex sandbox -- true` in the agent's home, folder and
  environment (`codex._sandbox_error`). When it fails, in LADO's container the agent runs
  with `--sandbox danger-full-access` and no permission profile, its mode's approvals kept,
  the container being its boundary as for every other CLI there; on a host it keeps the
  sandbox. Either way the launch warns (`lado start`, the UI's start notice, loop.log for a
  worker). macOS's sandbox is not bubblewrap: no probe there.
- A new session or worker whose CLI needs a login (`Provider.needs_login`, asked with the
  environment the agent would start from: Claude Code always; Codex when the model
  provider of the user's config, the chosen profile's, else the top level's, is OpenAI's,
  its default, or has `requires_openai_auth`) and has none is refused before anything of it is stored or made
  (`runtime.check_login`, `lado.logins.refusal`): `start_session` checks a new session and
  a resume by hand (`lado start` of a stopped session, the UI's Resume: `logins.RESUME`,
  "… so the session was not resumed: …", LAD-163) by the supervisor's provider, the one
  agent a resume starts, never LADO's own resume (`reason` `AT_START`, or `wait_for_login`:
  `lado update`'s `lado start --wait-for-login`, a hidden flag), and `spawn_worker` each
  worker by its own provider, both in
  `runtime.agents_env` over `runtime.agent_layers(project)`, the environment the agent would start from, so a project's
  secret that logs the CLI in counts; `lado start <git-url>`, `--new` and the UI's From
  scratch check before the clone or the folder (`runtime.check_new_session`). Only `no`
  refuses; an unreadable login goes on as below.
- An agent LADO resumes by itself whose CLI needs a login waits for it before anything else, as does a new
  one whose login went between the check and its launch: before its window starts, once
  `first_hook_blocker` has settled what it can (`runtime._before_window`, at every launch:
  it may give the agent its login, Codex's link), LADO asks the provider (`needs_login`,
  `login_status`) with the agent's launch environment (`runtime._held_for_login`); at `no`
  the agent is `waiting` with `logins.wait_reason` (`<CLI> is not
  logged in: log in in Settings → Agent CLIs, or set <variable>; the agent
  starts by itself once you do`), told and logged as a blocker's reason is; what needs no
  login is settled at once (`first_hook_blocker`: Claude Code's trust, its note in
  `loop.log` only; a question it would still ask waits for the window), and its window
  runs `lado login-wait` (`lado.login_wait`) instead of `lado.agent_env`: it reads and
  removes the launch file, and every `logins.POLL` seconds lays the file layers read anew
  (the outside folder, LADO's secrets, the session's project) over the environment it
  holds, never over LADO's and the provider's own variables, its provider's login taken
  whole from one layer (the launch file keeps the login shell's own login variables,
  `shell_login`, the lowest such layer), and asks again. Once logged
  in it runs `first_hook_blocker` there (the first run above: its note in loop.log only, a
  reason or warning also printed in the agent's terminal), marks the CLI's launch
  (`state.window_opened`, from which the limit above counts), puts the agent
  back to `starting` (or waits with that blocker's reason) and execs the CLI: the agent
  reaches its first hook with no restart. A login shell's change needs a new agent. A
  login LADO cannot read (`unknown`: a failure, a timeout, odd output) never holds an
  agent: the launch goes on with a warning. The UI shows the wait by `AgentInfo.login_wait`.
- An agent whose CLI asks the human before any hook (Claude Code's "trust this folder?"
  when LADO could not record it, Codex's; `Provider.first_hook_blocker`) waits from its
  start: after its launch's files and before its window starts (`runtime._before_window`, for start,
  resume and spawn), `state.block` sets it `waiting` with a `blocked` event, whose detail
  is why and what to answer. That reason holds while no `status` or `spawned` event came
  after it (`state.block_reasons`, read by `_Reasons`: `lado ls`, `list_agents`,
  `AgentInfo.status_reason`, Needs you), before the reason of failed messages. Its first
  `SESSION_START` ends that wait (also only that one: a compaction's session start leaves
  any other wait), and its queue is handed over as after any start; an answer that ends
  the CLI ("No, exit") is an end like any other (`agent_ended`, the window check). Who
  starts it is told the reason, or the provider's `warning` when it cannot tell: `lado
  start` on stderr, the UI's start in `Started.warnings`, `spawn_worker` in its result's
  `warnings`, and each once in `loop.log` (start, resume and spawn); a `note` goes to
  `loop.log` alone (`runtime._log_notes`).
- An agent `waiting` for the human (a dialog in its terminal) is `busy` again as soon as the
  human answers there: the neutral `WAITING` and `RESUMED` come in pairs with the same key
  (`Event.key`, the provider's id of the request), and only `RESUMED` with the key it waits
  for ends the wait (`state.wait`, `state.resume`: one conditional update, kept in
  `agents.waiting_for`). One open request at a time: a new one replaces the key, so of two
  open dialogs only the answer to the latest ends the wait (answered first, it ends the wait
  while the earlier dialog is still open). A wait without a key (failed messages, `runtime.sweep`) keeps the
  key of a wait already open, and any `RESUMED` ends it. A `RESUMED` of an agent not
  `waiting` (a late async hook after its turn's end, a stopped agent) changes nothing; any
  other status drops the key. `RESUMED` leaves the queue alone: a busy agent gets it when
  its turn ends.
  Claude Code (checked by hand with 2.1.289): `PermissionRequest` runs just before a dialog
  shows (with `bypassPermissions` only for an `AskUserQuestion` question, never for a call
  `dontAsk` refuses; mode `auto` not checked), and `Elicitation` before an MCP server's
  form; the tool call's `PostToolUse` or `PostToolUseFailure` (async: they run after every
  tool) and `ElicitationResult` are the answer. `PermissionRequest` has no `tool_use_id`,
  so the key is the tool and its input (an `AskUserQuestion`'s questions only: its answer
  adds to the input), or the MCP server of an elicitation. When the human refuses a
  permission or dismisses a question, no hook runs: the agent stays `waiting` until the
  human types; a refusal with a comment ends the wait at the turn's end.
  `Notification` is not used. Kilo and OpenCode: the plugin reports `permission.asked`,
  `question.asked` (WAITING) and `permission.replied` (also a refusal),
  `question.replied`, `question.rejected` (RESUMED) with the request's id, also for
  subagents' sessions; with `--auto` the permission events are not reported. Codex CLI
  (0.162, checked by hand): `PermissionRequest` runs before an approval dialog (a shell
  command that leaves the sandbox, an MCP tool call), its tool call's `PostToolUse` is the
  answer, keyed by the tool and its input; a cancelled MCP call runs no `PostToolUse`, so
  the wait ends with the turn's `Stop`.
- A message is a one-line `summary` (at most 200 characters; a longer or multi-line one is
  refused) and an optional `body` with the details. Only one short line per message reaches
  the recipient: `[from <sender>] <summary>`, plus ` (#<id>, <n> lines: call read_messages)`
  when there is a body, ` (#<id>, <n> lines, <k> artifacts: call read_messages)` with
  artifacts attached too, ` (#<id>, <k> artifacts: call read_messages)` with only those. A
  message with a body or an attachment is one to read (`state.TO_READ`): `read_messages`
  returns the caller's handed-over (`sent` or `delivered`), unread ones (with each
  attachment's full name, title, media type, size and whether it `changed` since) and
  marks them `read`; reading a `sent` one confirms it, as the agent has it in the tool's
  result (any channel); a `pending` one it first takes with the whole queue, in order, as
  every tool call does (`tool_result`, below), so a message that waited is returned at
  once, and its result's lines are those of the taken messages without anything to read.
  A stop or finish drops such a message unread.
- A `send_message` to agent X is refused, with nothing queued, while a message from X waits
  for the caller unreceived (`state.waiting_from`: `pending`, or handed over with
  something to read and not read): `X's message #<id> waits for you, so nothing was
  sent: ...` (`runtime._refuse_while_waiting`), carrying the caller's queue as any tool's
  error does. It compares sender and recipient only, so the "send your report" to a
  worker whose report is on its way never goes out; once the caller got the message (its
  line in that very error, its body by `read_messages`), the same send goes through. A
  message to or from `human` is never refused so: messages to the human stay
  `delivered`, never read. The supervisor stays quiet with the human: it does not relay reports,
  and the details are in `lado log`.
- The human is a participant of messages, `human` (design in
  [docs/design/ui.md](ui.md), The human in the session): agents write to it with
  `send_message(to="human")` and ask with `ask_human` (a question, up to 6 choices, a free
  answer by default); such a message is `delivered` at once into no window, and the UI's
  Activity chat shows it. The human writes from the UI's composer (`runtime.write_as_human`,
  only through the server's API; to the supervisor by default) through the same queue,
  confirmation and retries, and the agent gets `[from human] ...`. A message may carry the
  files the human uploaded (`artifacts.upload`, the session's scope; at most
  `MAX_HUMAN_FILES`, attached as `send_message` attaches; with files the text may be empty,
  the summary then `<n> file(s): <names>`); a run's worker reads such a file as `/<name>`.
  When the human writes to another agent, the supervisor gets a one-line copy from `lado`,
  `human wrote to <agent>: <summary> (#<id>[, <k> files])`, without the attachments, queued
  in the same transaction (answers and dismissals get none), and
  only while the supervisor runs: a stopped one would never get it, so there is none. An answer
  (`Answer to #<id>: <the choice, or the first line of the own answer>`, its body the
  comment on a choice or the whole own answer when it is longer than that line) or
  dismissal (`Dismissed #<id>`, with the human's comment as its body when they wrote one)
  comes to the agent the same way, the files the human attached as its artifacts. Several
  questions are one `ask_human` call each, as the tool's description tells agents: the
  human sees an agent's open questions in one card and answers them together. The answers
  to several open questions of one agent come together (`runtime.answer_questions`: each
  checked first, all queued and their questions closed in one transaction,
  `state.reply_to_questions`, then the agent's queue taken once), so an idle agent gets
  them in one hand-over and starts one turn; one the core refuses refuses them all, with
  nothing changed (`answer_question` and `dismiss_question` are one-reply calls of it).
  No agent may be named `human` or `lado` (`state.RESERVED`). Messages to `human` are never
  dropped (stop, finish). The open questions of an agent that ended or was finished in a
  running session are `closed`; every stop of a session (`state._stop_session`) makes the
  session's open questions `stopped`, as no agent is left to get an answer and a resume
  starts a new conversation. A resume (`runs.resume`, the one way back) then queues for the
  new supervisor, after its `session resumed`, one message from LADO listing the `stopped`
  questions no supervisor was told of, with their artifacts, to ask again what is still
  needed. `answered_by` of a `stopped` question holds that message's id: it is told once,
  and again only when the message was `dropped` (a failed resume, or a stop before the
  supervisor read it). A reply to a `stopped` question is refused, also while the session
  is stopped (`question #<id> is stopped`). Every agent is
  told how to answer the human (`runtime.HUMAN_REPLY_RULE`, the supervisor's first after its
  name, the workers' in `WORKER_INPUT`): the human does not see its terminal and text outside
  a tool call reaches nobody; a `[from human]` message that needs an answer is answered with
  `send_message(to="human")` or `ask_human`, one that needs none (thanks) gets no reply, and
  only text typed into its window without `[from human]` is answered in the window. The
  line of each message from the human that is no answer or dismissal ends with
  `runtime.HUMAN_REPLY_HINT`, ` (reply with send_message(to="human") or ask_human)`, after its
  `(#<id>, …: call read_messages)` part (`format_message`, which `confirm_sent` matches
  too). Weak models (Kilo, OpenCode on small models) answered in their terminal, as their
  CLIs' own prompts say text is shown to the user (LAD-274). At each turn's end, before the
  queue is handed over, the human's messages the agent got (not answers or dismissals) are
  checked (`state.check_replies`): `replied` if it wrote to `human` after it got them (by
  `sent_at`, when each was handed over, not by id), else `reminded`, and the agent gets one
  message from `lado`, `hooks.REPLY_REMINDER`: its answer to #<id> went only to its
  terminal; if it needs one, use `send_message(to="human")` or `ask_human`, else do
  nothing. A `reminded` message is decided at the first clean turn's end at which no
  message from `lado` to the agent is `pending` or `sent` (the reminder was handed over and
  confirmed): `replied` as above, else `missing`, which the chat shows as "replied only in
  its terminal". So each message gets at most one reminder and one verdict; the API shows
  `reminded` as no reply state. A turn that ended on an error checks nothing: the next clean
  turn decides, as the agent has seen the message by then.
- A text left unread gets one reminder, for every provider and role (LAD-234): a weak model
  may answer a message's line without calling `read_messages` and end its turn, and the
  body (a flow step, the human's request, a report) is lost to it. At a clean turn's end,
  right after the forgotten-reply check, so after the hook output's batch is confirmed and
  before this hook's hand-over, `state.check_unread` takes the agent's messages from any
  sender that are `delivered` with something to read (a body or artifacts), not `read` and
  never reminded (`messages.read_reminded`), and marks them reminded in the same
  transaction; with any, the agent gets one message from `lado`,
  `hooks.unread_reminder`: `you have not read message #<id> from <sender>: call
  read_messages to get its text; if it asks nothing of you, do nothing.` (several:
  `messages #3 from w1, #5 from w2 … their text`, as many as fit one line, the rest
  counted). A `sent` message is not checked: the agent has not had its turn with it yet. So
  each message gets at most one reminder; a turn that ended on an error checks nothing. The
  migration to schema 40 marks every message there reminded: one left unread before the
  update is not reminded.
- The lead recommends on each question to the human, a core mechanism of every kit and
  provider: when a flow gate opens (approval, choice, loop limit) or an agent other than
  the lead asks the human (`ask_human`), LADO asks the lead with one message from `lado`,
  `recommend on gate #<id>: <run> at <state>` or `recommend on question #<id> of <agent>`
  (`runs.recommendation_request`, `runtime.ask_recommendation`; its body the question,
  the options or choices, the note or the details, the artifacts the gate reads and
  `runtime.RECOMMEND_REQUEST`; the note's or the question's attachments attached), queued
  and marked `asked` in one transaction (`state.ask_recommendation`) and handed over as
  any message; when the lead's own `flow_advance` (or `flow_start`) opened the gate, the
  request is a notice in the tool's result. A lead that does not run is not asked: the gate
  or question opens all the same. The lead answers with its MCP tool `recommend(text, gate
  | question, choice, disagrees)` (`runtime.recommend`: one of `gate` or `question`, a
  text of at most `MAX_MESSAGE`, a gate's option as `lado answer` takes it, one of a
  question's choices, never its own question; a later call replaces it until the human
  answers), stored on the gate's or the question's row (schema 26) and shown in its card
  and in `lado answer`; the human answers whenever they want. A request still `pending`
  goes with its gate or question in the transaction that closes it (answer, dismissal,
  override, cancel, the asker's end). At the lead's turn's end (`hooks.handle`'s
  `TURN_END`, after `turn_failed` and before the queue is handed over, so a request in
  this hook's output is not counted) each open `asked` one whose request the lead got (a
  notice, or a message `delivered` or `read`) becomes `missing`, unless a resume is
  planned (`agents.resume_at`); the lead's end and a stop mark every `asked` one
  `missing`. Codex CLI runs no hook for a turn that ends on an API error: there it stays
  `asked` until the lead's next turn's end. LADO's lead instructions say to answer only
  with `recommend`, never with a separate message to the human, with a short view of its
  own and `disagrees` when it disagrees. Kit sdlc's supervisor paragraph "A gate opens…"
  still asks for a message to the human until the kit's own change.
- No prompt and no message text on an agent's command line, which `ps` shows to every user
  of the machine: the role and LADO's instructions go in a file (Claude Code
  `--append-system-prompt-file`, Kilo and OpenCode `instructions`), and an agent's first
  input (a worker's task or step, a resumed supervisor's messages from `lado`) is a pending
  message from `lado` in its queue, with the text as its body (`your task` or `flow <run>:
  step <state>` for a worker; `agents.task` keeps the full text). Its session-start hook
  makes it idle, which hands the queue over as any other (below): the agent gets one line
  and reads the text with `read_messages`. A spawn or resume that fails drops it with the
  rest of the queue; the next resume writes LADO's messages anew. A supervisor's queue may
  also hold the human's first message (`start_session(prompt=)`, checked by
  `runtime.check_prompt`: `lado start --prompt`, the New session window), a message from
  `human` queued after LADO's own (a resume's `session resumed`, a brief), whose summary is
  the fixed `runtime.FIRST_MESSAGE` and whose body is the whole text, also for one line, so
  the text never goes on a command line below; a failed start drops it with the queue.
  Kilo and OpenCode lose text typed into their TUI before its prompt has focus, which comes
  1.5 to 3 s after the server plugin's init, later under load (Kilo 7.8.8, OpenCode 1.18.35).
  So their session start is the TUI's: `opencode_tui_plugin.js`, which LADO gives the agent
  alone in `tui.json` of its config folder (`OPENCODE_TUI_CONFIG`, `KILO_TUI_CONFIG`), runs
  `lado hook tui.ready` on the first frame with a focused renderable, and the server plugin's
  init reports nothing. A message sent before that waits `pending` with no attempt counted,
  while the TUI takes its time; a report ends that: `tui.ready`, or with a live server plugin
  `tui.silent`, its timer counting from the plugin's init and not from the launch, so before
  the start's limit of 45 s (`Provider.start_silence`), past which the agent shows the reason
  of a silent start. A renderer without that API
  reports at once: a paste may be lost then and the sweep types it again. A TUI plugin that
  does not report (a CLI's change, or a TUI merely slow, which nothing tells apart) must not
  leave the agent `starting`: the server plugin, alive, runs `lado hook tui.silent` 30 s after
  its init (`tuiWait`, dropped at `dispose`), a `SESSION_START` with `Event.note`. When that
  start makes the agent ready, the note goes to its lead (`runtime.start_note`) and its queue
  is typed in as for any idle agent, so a TUI still blank loses it; once the agent is ready that
  hook is dropped before `state.seen`, as it would pass for a sign after a paste (`_plan`).
  `tui.ready` carries `Event.ready`, for what was typed in before it. A paste not confirmed
  starts over from that hook as a first attempt (`state.restart_typed`), and an agent busy
  for it alone is idle: no turn ran, so no hook would end that. The paste goes back to the
  queue after `RETRY_DELAYS[0]`, not at once, so a CLI that held it confirms it by
  `chat.message` and it is not typed twice. A real turn stays `busy` by itself; it can leave the
  second line of a paste of two unconfirmed, and the agent is then `idle` until that goes in.
  `hooks.handle` also ends a wait with no key, the one failed messages left, which
  `state.seen` has just put back in the queue; a dialog's wait, with its key, stays. Claude
  Code and Codex set neither field. Their queue's lines at launch
  (`Capabilities.notice_on_argv`), never a body, go on `--prompt` (`runtime._launch_command`),
  handed over then as `typed` with its first attempt and confirmed by `chat.message` as
  typed text, before or after `tui.ready`; the agent stays `starting` until its session
  start or that `chat.message`, whichever comes first. Codex CLI takes them as
  its own `[PROMPT]` argument, and starts its session (SessionStart) only when its first
  input is submitted (`Capabilities.session_start_on_first_input`): an agent of it with an
  empty queue (a new supervisor) first gets `runtime.FIRST_INPUT` from `lado`, a message
  like any other, so a Codex supervisor's start costs one short model turn. The line asks
  the agent to end that turn and never to wait: a model with a tool to wait takes "wait"
  literally, and the turn that does not end gets no messages. Codex's
  `SessionEnd` is not used: after `/resume` it runs for the conversation left, once the
  next one has started; an agent whose Codex exits is ended by the window check.
- A queue is handed over by one of two channels at a turn's end (and a third, mid-turn,
  below), kept with each message
  (`messages.channel`), and stays `sent` until the agent confirms it (then `delivered`):
  - `typed`: pasted into the agent's window, confirmed when its prompt-submit hook sees
    the message's line. A paste that ends in a backslash gets a space after it
    (`tmux.send_text`): Claude Code reads `\` + Enter as a line break and would not submit
    it; Kilo and OpenCode submit either.
  - `hook_output`: at a turn's end, where the provider can (`deliver_on_turn_end`) and the
    CLI does not ignore the output (`Event.output_ignored`), carried on in the turn-end
    hook's output. Kilo and OpenCode: the plugin sends it with `promptAsync` as the next
    user message, for which `chat.message` runs, so it is confirmed by its line as typed
    text is (Kilo 7.8.3, OpenCode 1.18.34, read in their bundles; the live test checks it);
    a `promptAsync` that fails is reported by the plugin as `plugin.error` (the neutral
    `HOOK_ERROR`), one line in `hooks.log`, and is no sign of life. Claude Code runs no
    UserPromptSubmit for a Stop hook's `block` reason; the Stop that ends the turn it went
    on to has `stop_hook_active` true (`Event.continued`; checked by hand with 2.1.291,
    also after two blocks in a row), which confirms the agent's `hook_output` messages, and
    only those: another Stop hook of the user's may have made the turn go on too. The turn
    that goes on from the output reads the batch's bodies at once (`read_messages` takes
    `sent` ones); what is left of the batch waits for that Stop. Claude Code and Codex
    take what a Stop hook that ended by itself printed
    (`Capabilities.output_taken_when_printed`): the hook's server half marks its batch
    printed right after the client's print (`agent_api.hook_done`) (`state.output_printed`, `messages.printed_at`; a failing mark is
    logged and leaves it unmarked, never `typed`), and their turn-end hooks get LADO's
    limit, `base.TURN_END_HOOK_TIMEOUT` (60 s: Claude Code's `Stop` and `StopFailure`,
    Codex's `Stop`; both kill a hook that runs longer and go on, checked by hand with
    2.1.296 and 0.162.0).
  Every path takes the queue the same way, `runtime.hand_over`: only from an idle agent
  with no batch sent and unconfirmed (checked as the queue is taken), which is then busy;
  so an agent has at most one sent batch at a time, and a new message waits while one
  handed over before is unconfirmed. A busy, waiting or starting agent's queue is handed
  over on every switch to idle (`hooks._idle`: its session start without a task, a
  conversation start, a turn's end), and by `runtime.sweep` when the agent is idle, so the
  session loop types in within one pass what every hook missed. A typed hand-over waits
  while the agent's CLI still holds open the turn its turn-end hook ended
  (`Provider.turn_open`, `runtime._turn_held`): Codex 0.162.0 runs its `Stop` hook before it
  closes the turn, and input typed in between joins the ending turn and never reaches the
  model (LAD-431). Codex's reads the agent's newest journal backwards from its end,
  64 KiB at a time (`codex.JOURNAL_CHUNK`), to the last turn event: open when it is
  `task_started`, with no `task_complete` or `turn_aborted` after it. A closed turn's event
  is at the very end; an open turn's start may lie megabytes back (a tool call writes tens
  of KB), and is read only while a message waits for it. No journal, no turn event in the
  whole journal or a line that is no JSON (one in writing) reads closed,
  so typing goes on as before. The queue stays, a hook's `become` is still set, and the
  session loop's sweep types it in on its first pass after the turn closed. Past
  `HOOK_OUTPUT_WAIT` after the agent's latest hook (`seen_at`) it is typed in anyway, with one
  line in `hooks.log`. The CLI's files are read only when something could be typed (a
  pending message, no sent batch, the agent taking input); a `hook_output` hand-over is never
  held, as Codex takes the hook's output as the turn's next input. Every other CLI's
  `turn_open` is False. At a turn's end the order
  is: confirm the `hook_output` batch the turn went on from, check the replies to the
  human, set idle and hand over, sweep; so a chain of turns that go on from the hook's
  output gets each new batch at once. A sender queues first and takes the queue of an idle
  agent second, a hook sets idle and takes the queue in one transaction
  (`state.take_pending`'s `become`), so the session loop never sees the agent idle with
  the queue the hook takes: exactly one of them hands a message over, and the sender's reply says `sent` also when a hook or the loop handed its
  message over in between (and refuses, as for an agent not running, when the agent was
  finished or stopped in between). A session's end refuses in one sentence of its own
  (`runtime.CUT_OFF`, a 400 at the server), however far the delivery got: the session is
  stopped by the database, which a stop marks before it kills tmux, or typing failed and
  its tmux session is gone (`loop.tmux_gone`, whatever tmux's words). A session the
  database does not know has no Resume: `no running agent` where a message is stored,
  `unknown session` when it was forgotten during the typing. In a running session, typing
  that fails because the recipient's window is closed (tmux lists the session's windows
  without it) refuses in a sentence naming the agent (`runtime.WINDOW_CLOSED`, a 400 at
  the server, the tool's error of `send_message`); so does a message a hook or the
  session's pass handed over in between whose recipient has not confirmed it, when its
  window is gone (the pass's own typing failed then). The message is left to the session
  loop's window check, which stops the agent and tells the sender it was not delivered.
  Any other failure of tmux stays an error, and the message stays as the stop or the sweep leaves it. tmux calls name a session and a window with `=`: tmux matches any other target by
  prefix, so text for a stopped `lad` would land in a running `lad-1`. A queue is taken
  only so, also an agent's first input, but for the third channel:
  - `tool_result`: in the middle of a turn, the result of any call of a `lado` MCP tool
    carries the caller's whole queue (`mcp_server._Server.call_tool`,
    `runtime.take_mid_turn`), after the tool's own content, under `runtime.MID_TURN`
    ("Messages that came during your turn:"); a tool that fails carries it in its error
    text, and `read_messages` takes it before it reads. The lines are `delivered` at once
    (`sent_at` set): the agent has them as it has `read_messages`' result, so no hook
    confirms them, no turn's end hands them over again and the sweep never retypes them.
    Without a queue the result is unchanged. Before 0.45.0 a message to a busy agent
    waited for its turn's end, and a supervisor that waited for a worker inside its turn
    asked again for a report it had (LAD-172). The lines go twice: a text block after the
    tool's content and `lado_messages` in its structured content, when there is one,
    since the CLIs show the model different parts: OpenCode the content when there is any
    (its structured content only for a result without content; read in its 1.18 bundle,
    errors as their text blocks), Claude Code the structured content (seen in a session:
    `{"result": ...}`), Codex the structured content when there is one (its
    `FunctionCallOutputPayload` from a `CallToolResult`, open source, not re-read for
    this change); Kilo's binary has no readable bundle, as OpenCode's fork it is taken to
    behave as OpenCode. Either way the model gets the lines once.
  What was handed
  over and is unconfirmed is typed again only by the sweep's rule (below), also into a
  busy agent whose window shows no sign of having taken it; never into one that is
  waiting, starting or stopped.
- What happens to an unconfirmed message is one rule, `runtime.sweep` (`_plan`), run by
  `send_message` to the agent, by each of its hooks that makes it idle, and every
  `loop.INTERVAL` seconds by the session loop (below). Each hand-over is an attempt; after
  the n-th, the message is left alone for `RETRY_DELAYS[n-1]` seconds (15, 30, 60). A
  message the agent read (`read_messages`) is confirmed and out of this rule: never typed
  again, never failed, nor failed with its batch. Then, by its channel:
  - `hook_output` (its first attempt): for a provider whose CLI takes what the hook
    printed (`output_taken_when_printed`: Claude Code, Codex), the delay is not
    `RETRY_DELAYS[0]` but the fact of the print: a batch marked printed waits for the
    end of the turn that goes on from it, however long its model steps run without a
    hook, up to `runtime.HOOK_OUTPUT_BACKSTOP` (600 s, the CLIs' own default hook limit:
    only a CLI that broke its promise to take it gets there); one never marked printed
    (the hook was killed or failed before the print) waits `runtime.HOOK_OUTPUT_WAIT`,
    the hook's limit and 15 s, after which no print can come. Kilo and OpenCode (more
    can fail after the plugin's print) wait `RETRY_DELAYS[0]`. Then, if no hook of the
    agent ran since (the CLI did not take the output, the hook failed after the
    hand-over, or the turn goes on that long without a hook), it is typed in, once, with
    the queue, and is `typed` from then on: a turn that did take it gets it twice, which
    is better than never (the human's decision); if a hook ran and the agent takes input,
    it goes back to the queue; if a hook ran and the agent is busy, it is left to the
    turn's end. It never fails by this channel. A batch the CLI did not take stops waiting
    for a turn that goes on from it, so a later turn another Stop hook makes go on never
    confirms it: a turn's end without `Event.continued`, or a hook that fails after the
    hand-over (`agent_api`, its own batch only), makes it `typed`
    (`state.output_not_taken`), and the rule below takes it on: with the agent idle, it
    goes back to the queue after the delay and is typed in by the same sweep.
  - `typed`: if no hook of the agent ran since the paste (`agents.seen_at`; a dialog took
    the text) and the agent is busy, it is pasted again with the queue; if hooks ran but no
    prompt held its line and the agent is idle, it goes back to the queue and is delivered
    as usual. After `1 + len(RETRY_DELAYS)` attempts and the last
  delay it is `failed` (`lado log`): the agent is set `waiting`, `lado ls` and
  `list_agents` (`status_reason`) say why and what the human can do (until the agent's next
  hook), and nothing more is typed into it in that sweep; the messages typed together with
  it that are not back in the queue fail with it, attempts left or not; the sender of each
  (the supervisor for LADO's own messages) gets one line from `lado`; a failed notice is not
  reported. The agent's first hook after that puts the messages no hook ran after back in
  the queue with their attempts from 0; the ones it saw and never confirmed stay failed.
  - The hold (`runtime._hold_until`): a `typed` message of a launch with a queue folder is
    neither typed again nor failed while no `lado server` runs, nor after the server's start
    (`server.json`'s `started`) while the agent made no request since, up to
    `runtime.START_HOLD` (60 s) after it; the delays then count from the hold's end. Its
    receipt may still be in the hook's retries or its queue on disk
    (docs/design/agent-api.md, "The hold after an outage"). A launch without a queue folder
    (an older LADO's, left running) is not held.
  - A launch marked refused (its hooks refused because LADO's key is gone, or its version
    not served: `agent_api.mark_refused`, the event `hooks_refused` until
    its next `spawned`) has its pending and unconfirmed messages failed at once, its
    senders told once, and waits with the notice as its reason; nothing is handed over to
    it again, and a message to it fails at once with the reason and `lado stop`, then
    `lado start` in the send's result (docs/design/agent-api.md, "A refused launch").
  `LADO_RETRY_DELAYS` (`2,0.5,0.5`) replaces the delays in the processes started with it:
  only tests set it, the integration tests for each test (`tests/integration/conftest.py`,
  also `runtime.RETRY_DELAYS` in the test's own process); a test that moves time itself
  takes the `production_retry_delays` fixture. `LADO_HOOK_OUTPUT_WAIT` and
  `LADO_HOOK_OUTPUT_BACKSTOP` (seconds) replace those two waits likewise; only tests set
  them, each test itself, never the integration conftest. A test whose agent is the fake
  provider with that flag (`fake-printed`) takes the `fakes_known_to_lado` fixture, so
  its session loop, whose sweep asks the agent's provider, knows the fake providers.
- The session loop is the passes of a running session (`loop.passes`), in a thread of `lado
  server` under the session's lock, on the session's recorded tmux socket and timings
  ([agent-api.md](agent-api.md), "The sessions' passes in the server"); `lado start` (also a
  resume) wakes the server's keeper, which takes the session within a second. It
  sweeps the session every `loop.INTERVAL` seconds (2; `LADO_LOOP_INTERVAL`, a positive
  number of seconds, replaces it in the processes started with it, and a value that is none
  stops them with an error at once; only tests set it, the integration tests to 0.25 s in
  `tests/integration/conftest.py`, with `loop.INTERVAL` in the test's own process; it is
  part of how long `loop.wait_stopped` waits, three of them plus `state.BUSY_TIMEOUT`
  (`loop.stop_ceiling`); `loop.log` names it at the
  loop's start), so an unconfirmed message is typed again or failed on time with no send
  and no hook. Its passes keep one connection to `lado.db` for the loop's run
  (`state.kept_connection`): opening one parses the whole schema, which made nearly all of
  an idle pass's CPU at eight a pass; each call still checks the schema and the file and
  leaves no transaction. A loop killed with its connection open (its container's end)
  leaves the last commits in `lado.db-wal`, which the next connection reads: only a reader
  that ignores the log (an `immutable` open) misses them. Before each sweep it looks at the session's windows
  (`runtime.check_windows`, one `tmux list-windows`, no screen; the pass's only tmux call):
  an agent not stopped whose window opened and is missing in two passes in a row has ended
  (`agent_ended`), so a CLI that crashed before its first hook or in a turn is `stopped`
  within a few seconds. The agent's row is written before the slow part of its spawn (its
  task queued, the launch command, the first-hook blocker, the tmux call), so the spawn
  marks its window opened (`agents.window_at`, `state.window_opened`) right after
  `tmux new-window` (a worker) or `new-session` (the supervisor) returns, and the check
  leaves an agent without the mark alone however many passes miss its window, up to
  `runtime.SPAWN_DEADLINE` (60 s) from its row: past it the spawning process died, and the
  agent ends at once with "its start ended before its window opened" (`SPAWN_DIED`).
  After it the pass looks for agents a screen holds before any hook
  (`runtime.check_starts`, the safety net above).
  A failing list changes nothing: only then
  a `tmux has-session` tells a gone tmux session (the loop ends) from another failure (an
  error of the pass; a tmux that cannot run is one too; `loop.tmux_gone`). The supervisor's
  window, when it was the last, takes the tmux session with
  it: that stays "tmux session is gone". One per session: it holds an exclusive
  `flock` on `LADO_HOME/loop/<session>.lock` (gone with the process, no pid file); a second
  one exits when it cannot take the lock within `loop.LOCK_WAIT` (0.1 s, so a moment's lock
  check by `lado ls` does not make a starting loop exit). It ends, writing
  why to `LADO_HOME/loop.log`, when the
  session is stopped or gone (before each pass), its tmux session is gone (as above), or `lado.db` has another schema
  version than its own (`state.SchemaError` of any connection of a pass, so it never
  migrates). It ends writing nothing when `LADO_HOME/lado.db` is gone (`loop.home_gone`,
  before taking its lock, before each pass, after a pass that failed and before the statistics
  kick), so a home deleted by hand or under a stop that timed out is not made again. While it
  runs, `state.home_not_made` keeps its process from making LADO_HOME or `lado.db` again: a
  home deleted in the middle of a pass fails the rest of it, and the loop ends silently. A hook
  likewise exits 0 writing nothing when `lado.db` is gone (`agent_api`: the session-end hook
  of an agent killed by a stop may come after the home was deleted). `lado stop`, `--all` and the UI's Stop
  return only after the loop has ended (`runtime.stop_session`, `loop.wait_stopped`, up to
  `loop.stop_ceiling`: three intervals plus the database's lock wait, `state.BUSY_TIMEOUT`,
  since the loop ends only after its current pass, whose calls may wait on a locked
  `lado.db`, and a busy machine may not schedule it for seconds; `--all` spends that ceiling
  once for all its loops; a loop that does not end fails the stop, the session staying
  stopped); `lado
  update` and `lado uninstall` stop with `wait=False` and wait themselves, with their own
  errors. An error in a pass is
  written there too with its traceback (and once to `errors.jsonl`, `telemetry.record`;
  a locked `lado.db`, `loop.is_locked`, only once it has failed the passes for
  `loop.LOCK_GRACE` seconds, 60), and the loop goes on. While the same error
  repeats, it writes one short line at most every `loop.REPEAT_NOTE` seconds (60) and the
  count when another error comes or passes work again. After a pass it kicks the
  statistics sender at most every `telemetry.KICK_EVERY` (`telemetry.kick`). `lado ls` marks a running session
  whose loop does not run (its lock is free) and says to run `lado attach <session>`:
  `lado attach`, and `lado start` on a running session (which still refuses), start the
  loop again when its lock is free. `lado forget` removes the lock file.
- Read-only roles: a role's `read_only: true` (`kits.AGENT_KEYS`, a bool, `AgentDef.read_only`;
  `lado kits show` prints `read-only: yes`, `lado kits check` the read-only roles; a kit
  supervisor that does not lead keeps none, said in `Environment.warnings`) makes its agent
  change nothing in the repository, for its whole life, in three layers; an agent without
  it runs exactly as before. 1. Its CLI's edit tools are taken away in the agent's own
  config (`AgentSpec.read_only`), only on a CLI with `Capabilities.deny_edit_tools`, set
  after a check by hand: Claude Code adds `EDIT_TOOLS` (Edit, Write, NotebookEdit) to
  `permissions.deny`, which takes them out of the tool list also with bypassPermissions,
  its Task subagents' too (checked with 2.1.296 on haiku);
  OpenCode and Kilo set `permission.edit: deny`, globally and in each of their
  `BUILT_IN_AGENTS` (a repo's or the user's `agent.<name>.permission.edit: allow` would
  beat the global rule; checked with OpenCode 1.18.35 and Kilo 7.8.8 under `--auto`: edit,
  write and patch gone, also for their subagents). Not covered there: an agent of the
  repo's or the user's own config with its own edit rule (a custom subagent,
  `default_agent`). Codex CLI sets `features.worktrees = false` (its `create_worktree`
  changes the repository); with that, a model Codex has no metadata for (all local ones)
  gets no tool that writes files but the shell (0.162 on LM Studio's qwen3.5-35b-a3b, the
  request's tools read in a bridge, under `default` and bypassPermissions;
  `providers/codex.py`). Not covered there: a model Codex has metadata for (OpenAI's) may
  get an apply_patch tool, which no config key takes away (unchecked: paid), so each
  read-only Codex agent's launch warns about it; a shell `apply_patch <<EOF` runs as
  Codex's own apply_patch, as any shell command may change a file (layer 3 reports it).
  `runtime._spec` refuses a read-only agent on a CLI without the capability before
  anything is stored or made (a lead before the session is added, a worker before its
  worktree), naming the providers that can. These claims hold for each provider's `TESTED_VERSION`; another
  version is `lado doctor`'s usual warning. LADO's instructions get a paragraph
  (`runtime.READ_ONLY_INSTRUCTIONS`): no changes through the shell either. 2. A read-only
  supervisor's `lado mcp` has no `COMMAND_TOOLS` (`mcp_server.py`). 3. Its hooks take a
  git fingerprint (`fingerprint.py`) at each turn's start (PROMPT_SUBMIT) and end
  (TURN_END, before it is idle, so before any queue goes), kept in its config folder as
  `hooks.BASELINE` (`open` from a turn's start to its end, then `closed` with the end's
  fingerprint; when the queue goes in the turn-end hook's output it is `continued`: that
  end starts the turn that goes on from it, which Claude Code and Codex run with no
  prompt-submit hook, and whose prompt-submit hook in OpenCode and Kilo, `chat.message`
  for `promptAsync`, replaces it without comparing; one still `open` at a turn's start, a
  turn whose end ran no hook, is compared then, worded `since <agent>'s turn started (its
  end was not seen)`). A difference is a `repo_changed` event and one line from `lado` to its lead
  (`runtime.repo_changed`, the human for a read-only supervisor), `while <agent>'s turn
  the repository changed: ...` (another agent may share the worktree), the whole list in
  the body when the line cannot hold it; nothing is blocked. The hook's client half takes
  the fingerprint from its arguments (`--read-only`, `agent_client.take_snapshot`), the
  server half only for a hook without them (`hooks._fingerprint`). Its git runs within what
  the CLI gives the hook: `agent_client.deadline` from the hook's start, the
  provider's `hook_limit` (`--limit`), the timeout of the handler LADO writes (Claude Code: 600 s when
  it sets none, read in its binary, and `base.TURN_END_HOOK_TIMEOUT` for its turn-end hooks;
  Codex: shared with `hook_hash`; OpenCode and Kilo none) less `STARTUP_RESERVE` and
  `QUEUE_RESERVE`, at most `fingerprint.BUDGET` (2 s); under `MIN_BUDGET`, on a git
  error or timeout, or on any other error of the fingerprint (`agent_client.snapshot`),
  it is `repo_check_failed`, told to the lead once per launch
  (`state.has_kind`), and the hook goes on.
- In LADO's container (`update.in_container`) every agent's instructions, on every
  provider and a read-only role's too, get a paragraph after the read-only one and before
  `MESSAGING` (`runtime.CONTAINER_INSTRUCTIONS`): a tool the repository needs and lacks is
  installed with mise into the home volume, by the repository's version files or as
  `<tool>@<version>` run through `mise exec`; no file is added to the repository unless the
  human asks; Node is the image's 22; apt packages and databases cannot be installed; a
  version mise refuses is reported, its checks never switched off. Then one sentence by
  role (`agent.name == SUPERVISOR`): the supervisor alone sets a container-wide default
  (`mise use -g`, `CONTAINER_SUPERVISOR`), a worker, a flow run's too, asks it
  (`CONTAINER_WORKER`). It is a rule of the instructions only: every agent has the shell.
  Outside a container the paragraph is absent. The image's side: docs/design/modules.md,
  `docker/`.
- Agents talk only through LADO's MCP tools. A CLI's own agent messaging is switched off
  (Claude Code: `SendMessage` and `ListAgents` are denied in the agent's settings, and the
  `lado` MCP server has `alwaysLoad`, so its tools are not hidden behind tool search; a
  kit's servers have it too, as 2.1.346 and later otherwise give the model only their tools'
  names behind `ToolSearch`, which a weak model may never search), and so
  is self-updating (Kilo and OpenCode: `autoupdate: false`, and `KILO_DISABLE_AUTOUPDATE=1`
  or `OPENCODE_DISABLE_AUTOUPDATE=1`). Their snapshots (their undo; git keeps the history)
  are off too (`snapshot: false`): on a slow repo their setup stops the agent on a question
  for the human.
- Claude Code starts an agent's first turn after its SessionStart hooks, not after its MCP
  servers, and defers the tools of a server that connects later, `alwaysLoad` or not (a
  kit's server that connects late stays named in the list of deferred tools, and the agent
  loads its tools through the tool search: LADO waits for its own server only). So
  the `lado` MCP server records `mcp_ready` (with the launch's instance) when the CLI lists
  its tools, and the session-start hook of a provider with `hold_first_turn` waits for it
  (looking every `hooks.MCP_READY_POLL`, 0.02 s, at most `hooks.MCP_READY_TIMEOUT`, and in
  `lado server` no longer than the hook's `Lado-Wait` allows; giving up is written to
  `hooks.log`), before the event's transaction (`hooks.prepare`). The server's process is `lado.mcp_stdio`, which every
  provider's config starts straight away (`providers.base.mcp_server`; `lado mcp` runs the
  same). `lado mcp` is in two halves, the same for every agent, role, kit and provider: its
  front (`mcp_stdio.Front`) holds the client's stdio and loads none of LADO's state nor
  the MCP SDK (`tests/test_lazy_imports.py`); it reaches state only through the calls of
  `agent_client`, served by `lado server`: `mcp_refusal` (the token check of `main`, before
  stdio is claimed), `mcp_answer`, `mcp_call` and `mcp_ready`. Each checks the token before
  it reads anything; a refusal reads and records nothing. A `lado mcp` with no server's
  address (an older LADO's launch left running) answers with the notice to restart its
  session instead (`mcp_stdio.notice`; agent-api.md, "An older launch"). The front sends
  each request but a tool call (the protocol's
  housekeeping, `initialize`, `server/discover`, `ping`, the lists, `subscriptions/listen`,
  and any other, `resources/read` too) to `lado server`
  (`agent_client.mcp_answer`, `POST /mcp/answer`, [agent-api.md](agent-api.md)), whose
  SDK answers it for the agent's tool set and the client's protocol version, both the
  handshake era and 2026-07-28's (Claude Code since 2.1.332 opens with `server/discover`),
  about 0.04 s after `lado mcp`'s start for either; it records `mcp_ready` itself after
  the first `tools/list`. Each tool call, of the ten simple tools, `list_models`,
  `finish_worker`, `spawn_worker`, `flow_start`, `flow_cancel` and `start_session`
  (`agent_client.SERVER_TOOLS`) or of a name the SDK refuses,
  goes to `lado server` as one request with an id of its own (`agent_client.mcp_call`,
  `POST /mcp/call`) on a thread of its own, its answer written when it comes; the server
  makes it once per id by its SDK, on the session's tmux socket, and `write_artifact`'s file
  is read here and sent as bytes. `list_models`
  takes the agents' environment of the session's record, never the server's, and `lado
  mcp` sends its own environment with the call for a session in `LADO_AGENT_ENV=inherit`
  mode, kept nowhere; a session started before the record is refused with `lado stop`, then
  `lado start` (agent-api.md, "list_models in the server"). `finish_worker` runs its git on
  that same environment, resolved once per call, and closes the window on the session's
  socket (agent-api.md, "finish_worker in the server"). `spawn_worker` starts the worker in
  the server: its layers resolved once per call from that record, every git of the call on
  them, the worker's own LADO settings (`LADO_ENV_DIR`, `LADO_REPOS`) from
  the record, its window on the session's socket; the supervisor's `lado mcp` starts no login
  shell, reads no secret and runs no git for it (agent-api.md, "spawn_worker in the server").
  `flow_start` makes the run in the server, its git on that same environment, and
  `flow_cancel` closes the run's workers' windows on the session's socket; a run's end, by
  `flow_advance` here or by the human's answer in the UI, runs its git on
  that environment too, resolved before the move is stored (agent-api.md, "The run tools in
  the server"). `start_session` starts the new session in the server, acting for the
  caller: the new session records the caller's record (its socket and the sources of its
  agents' environment), its checks run on the caller's layers resolved once, and no
  process of the supervisor's tree runs its login shell, git or tmux
  (agent-api.md, "start_session in the server"). A call the server never
  answered says whether it may have been made (agent-api.md, "The client as built"). The
  SDK never loads in `lado mcp`; a notification and a client's answer go
  nowhere. A request the server does not answer
  gets a JSON-RPC error saying why, and `lado mcp` goes on. A CLI ends its MCP server by
  closing its input, and
  reads nothing after it: at that end `lado mcp` ends at once with code 0, whatever it is
  doing (the SDK still loading, a read of state, a tool call, which is cut there), having
  finished only a cache file it was writing and, for at most 1 s (`WRITE_GRACE`: a client
  that stopped reading would hold it for ever), a line it was writing to the client. A thread of the
  front only reads the input, so nothing it waits for hides the end. Without it a `lado
  mcp` outlived its agent on macOS, where no signal follows the input's end (see Kilo's
  note under "Hook events by CLI"). The argv and environment of `lado mcp` in each
  provider's config are as before, so an agent launched by the previous release keeps its
  tools after an update, and the way back is the usual one (`lado stop`, the install,
  `lado start`). Verified by hand with Claude Code 2.1.289; the tested
  version is `providers/claude.py`'s `TESTED_VERSION` (`lado doctor` warns about others);
  the live test checks w1's transcript. Codex CLI needs no hold: its first turn waits for a
  `required` MCP server, which `lado` is in its config, and one that fails to start makes
  Codex exit (0.162, checked by hand; the window check ends the agent).

## An agent's launch: render and materialize

A provider's launch of an agent is made in two halves, so that what an agent needs can be
had without writing it, and written where the agent runs:

- `Provider.render(agent, session, spec, folder, notice)` returns a `Bundle`
  (`providers/base.py`): the files under the agent's config folder, each `Text` (written as
  it is: the role), `Json` (written as `json.dumps(data, indent=2)`) or `Toml` (written by
  `lado.toml_text`), each with a `mode` when it must have one (Codex's `config.toml`,
  `0600`, an existing file too), the links in it to skill folders, the folders and files in
  it removed first (`clear`), the folders made in it, empty when nothing else is put there
  (`folders`), and the `Launch` (argv, variables, warnings, model, `cli_env`). It is pure:
  it may read LADO's database and the user's and the repository's files, and writes,
  removes or links nothing, makes no folder and starts no process, git and the agent CLI
  included. `folder` is a handle of the agent's place (`places.agent_folder`, of
  `base.config_path`) it does not make; a path in it goes into the launch as text for the
  process there (`base.in_folder`, refusing a folder that is not a handle). What has side
  effects stays before it, in `runtime._spec`, and reaches it through the spec: the agent's
  temporary and queue folders, its token and the token's key record; and, read by
  `runtime._launch_command` once a worker's worktree is made, the git folders of the
  agent's folder (`AgentSpec.git`, `gitpaths.folders`: one `rev-parse` for the top, the git
  folder and the common one, each asked alone when it fails). A render that only names the
  agent's variables takes `base.agent_env_names`, which mints no token.
- LADO's interpreter is the placeholder `${LADO}` (`base.LADO`) in a rendered launch:
  `runtime._spec` asks `base.mcp_server` and `kits.ResolvedAgent.mcp_servers` (with
  `mcp_exec.wrap`) for it, and the provider passes it to `hook_command` (or `hook_argv`).
  It is put in only where the bundle says: an argv element that is it whole, and the places
  a `Json` or `Toml` file lists (`lado`, each a path of keys and indexes into its data;
  `base.put_lado`). There a string that is it whole becomes the interpreter's path, and one
  that starts with `${LADO} ` (a hook's shell command) gets the path quoted for the shell,
  so the command is what `shlex.join` made before. Each provider lists the commands of the
  MCP servers LADO's interpreter runs (`base.lado_servers`: its own and a kit's started by
  `lado.mcp_exec`) and of its hooks; a kit's argument or variable that spells `${LADO}` is
  the kit's text, written as given, and so is a notice line on the argv. A listed place
  without it (a renderer's mistake), a variable holding it, or a path out of the folder is
  refused before anything is written (ValueError).
- A variable may hold the text of one of the bundle's files as written (`Bundle.file_env`,
  a variable's name to the file's path): `base.write` sets it to the very text it writes,
  the interpreter put in at the file's listed places, after the Launch's own variables.
  Such a variable that the Launch sets too, or whose file the bundle lacks, is refused
  before anything is written. OpenCode's `OPENCODE_CONFIG_CONTENT` and Kilo's
  `KILO_CONFIG_CONTENT` (`OpenCodeFamily.config_variable`) are named so.
- `Provider.materialize(bundle, folder, cwd, env)`, both folders handles of this machine
  (anything else refused, naming `materialize`, before a file is written or a command
  run), writes the bundle here through the provider's step `write_launch(bundle, folder,
  cwd, env)`, by default `base.write` (the folder made, `clear` removed, the folders, the
  files with their modes, then the links, the interpreter put in), then settles the CLI's
  own config (`first_hook_blocker`: Claude Code's trust, first run and key approval,
  `edit_config`; Codex's login), and returns the `Launch` and the `Blocker`.
  `runtime._before_window` calls it where the blocker was asked before, after LADO's own
  launch files (git authors, gh and glab configs) and before the window's `env.json`; the
  order of the writes is the one of the launch before the split.
- A provider whose launch needs facts only the place where the agent runs has takes them in
  its `write_launch`, around `base.write`, with `env` (the agent's environment) and `cwd`.
  Codex renders a `CodexBundle`, which adds what its step needs. Its `write_launch` asks
  the installed Codex for its own list of models (`codex debug models --bundled`, in the
  agent's home) to build a model server's catalogue, `models.json` (without one,
  `model_catalog_json` leaves the config, with a warning); puts the interpreter in and
  hashes LADO's hooks again over their written commands, as Codex trusts a hook by the hash
  of its command; writes the bundle; then on Linux probes Codex's sandbox (`codex sandbox
  -- true`): in LADO's container a sandbox that cannot start leaves the config without the
  permission profile and the argv with `--sandbox danger-full-access` before the notice,
  elsewhere a warning. The order is the launch's before the split: the list of models
  before `config.toml`, the probe after it, the login last.
- OpenCode and Kilo render an `OpenCodeBundle` (`opencode_family.py`): `role.md`, the config
  file (`kilo.json` / `opencode.json`, the interpreter listed in the plugin's hooks and in
  the MCP servers LADO runs), `tui.json` (the TUI plugin's hook listed), the skill links
  under `skills/` (cleared first), the argv and the variables, the config's text as
  `file_env`; with the agent's state folder and the user's state root, read from the spec's
  environment at render. Their `write_launch` writes the bundle, then seeds the state folder
  (`OpenCodeFamily.seed_state`, below), each file only when the agent's lacks it, with a
  warning for a user's file it cannot read. The plugins stay `file://` URIs of LADO's
  installed package.

Every provider renders (`Provider.render` is abstract: a provider class without it cannot
be made; `tests/test_launch_bundle.py` names the four CLIs), and so do the tests' fake
providers ("fake-codex" on Codex's own server part and `write_launch`). `base.prepare`
renders the agent's launch for its folder at its session's place, and refuses by name
(ValueError) a render that gives no bundle: its spec names the interpreter by the
placeholder, which nothing would put in. A bundle for another place is refused at
`materialize`, before anything is written. The waiting window of
a login (`lado.login_wait`) still calls `first_hook_blocker` itself once logged in. LADO's
own files of a launch (the folders above, the token's key record, the lead skills, the git
author files, the gh and glab configs, `env.json`) are the runtime's, not the bundle's.
Read at render on this machine, as long as it is the only place: the real path of the
agent's folder in Codex's hook trust key, and the repository's git folders.

## Where agents run: the execution backend

Everything LADO does to an agent's process goes through one interface,
`ExecutionBackend` in `lado/execution.py`: start a session's host with its supervisor's
window, launch a worker's window, whether the session is there and which agents' windows it
has, kill a window or the session, type text into an agent (every delivery), open an
agent's terminal for the UI, follow its size and close it, close a home's viewers, open a
gate's popup, and the command `lado attach` runs. Its only implementation, `LocalBackend`,
runs them in tmux on one socket and calls `tmux.<function>` at call time (the tests'
`fake_tmux` replaces those). No module of the core but `execution.py`, `tmux.py` and
`gui_session.py` imports `lado.tmux`; the doctor's tmux check keeps the version names it
reads (`tests/test_execution_imports.py` holds the rule). tmux's errors and the socket's
binding are re-exported under neutral names (`ExecutionError`, `Missing`, `NoSocket`,
`SOCKET_VARIABLE`, `socket`, `using`).

A backend is got for a session, `execution.for_session(name or row)`, and carries the place
it acts on: the tmux socket the session recorded at its start (`sessions.environment`). So
a call reaches the session's own tmux server whoever makes it and in whatever thread: the
UI's composer and answers, which run in a request without any binding, and the agent's
terminal, whose size checks and close run later in the server's worker thread, reach a
session started on another `LADO_TMUX_SOCKET` than `lado server`'s. A context that already
acts for a session (`execution.using`: a hook's server half and the tool calls through
`runtime.session_environment`, the sessions' passes, a hook handled in the agent's own
process on its environment's socket) keeps its socket; such a binding is only made by
session-scoped code. A session that recorded no socket is acted on as before: on the socket
bound for the context (a hook's server half refuses it, `NoSocket`), else the process's
own. `execution.local()` is this process's own place.

The paths the core keeps for agents and runs (an agent's config folder, a worker's or a
run's worktree, the session's repository) cross the core's seams as handles of a place
(`lado/places.py`): a place and an absolute path in it. `start_host` and `launch` take the
working folder as one, a `GitWorkspace`'s root and the folders its verbs name are ones,
and so are the folders `render` and `materialize` take. They are made from the session's
records in `places.py` only; a session's place (`places.of`) is this machine for every
session, stored nowhere, and a handle of it is the absolute path used before handles, so
the files, command lines, git commands, tmux calls and rows are the same. Each local
implementation refuses a plain path (`TypeError`) or a handle of another place
(`places.ForeignPlace`) by the verb's name before it acts, so a caller left on a string
fails loudly; `tests/test_place_handles.py` keeps handles made only in `places.py` and
resolved only in the local implementations. A backend's `place` is where its agents run:
`LocalBackend`'s is this machine whatever its tmux socket.

Viewers are made on their session's socket and closed there: `lado stop` and the
container's stop close one session's (`terminal.close_viewers(session)`), and the server's
start and `lado uninstall` close all of this home's, on the process's socket and on each
socket a session recorded (read only from `lado.db`, on any schema). The process's own socket
stays strict; a recorded one whose tmux fails otherwise (a server of another tmux version)
is skipped with a line in the error journal (`terminal:close_viewers`), so it never stops
the server's start or an uninstall.

A popup is optional: a backend without one refuses it by name (`execution.Unsupported`, an
`ExecutionError`); the gate stays open in `lado.db`, so the UI and `lado ls` show it, and
`runs._popup` writes one line to the error journal (`runs:popup`). The local backend has
popups.

What acts on LADO's own tmux server and no session is a module function, not a verb:
login windows (`host_open_window`, `host_sessions`, `host_pane_text`, `host_kill`,
`host_terminal`, lado.logins and `terminal.open_login`) and `lado uninstall`'s teardown
(`host_server_running`, `host_kill_server`, and `host_pane_pids` on each session's recorded
socket).

## LADO's own git

LADO runs git of its own in a session's repository, its agents' worktrees and its runs'
worktrees: the work state and finish preview (the UI, `finish_worker`), the merge check
and close of a flow run, a worktree's add and removal, a branch's deletion, the projects'
unpushed scan, the providers' look-ups (`providers/gitpaths.py`). Agents write to those
folders and to the repository's common git folder, which every worktree shares (`git
config` in a worktree writes the common config). So that no setting, hook or attributes
line an agent leaves there runs a program as LADO, every such command is built by
`lado/trusted_git.py`, and the module refuses a command it does not know (`ValueError`),
so a new one is classified there on purpose.

The core reaches that git through one interface, `GitWorkspace` (`lado/git_workspace.py`):
the operations the core does (the current branch, the origin, the root and first commit,
branches, worktrees added, removed, pruned and listed, a branch deleted, the work state with
what is gone and its tip, the merge check, changes in a worktree, a work's removal, a
leftover branch's check and removal, the worktrees folder excluded and included, the
repository's own filters, a folder's config values and remote URLs, the projects' unpushed
reads, the providers' path look-ups), each with a parsed result. Its only implementation,
`LocalGitWorkspace`, runs git on this machine through `trusted_git`; a later way to run
sessions implements the same interface where the repository lives.

- Getting one: `for_session(sess)` for a session's repository, `at(handle, env, timeout)`
  for a handle (a worker's worktree), `local(folder, env, timeout)` for a folder of no
  session (a folder checked to hold one, a project's repositories, a clone's target, the
  commit author's look-up, the providers'). Getting one runs no git. Its root and the
  folders its verbs name are handles of its place ("Where agents run" above).
- The environment: the one given, else the one bound in the current context
  (`git_workspace.GIT_ENV`, bound by `runtime.git_environment` for a call that acts for a
  session in `lado server`), else the process's, read at each operation. A finish and a run's
  close run on the session's agents' environment; the work view
  (`GET /api/sessions/{s}/agents/{a}/details`) and the finish preview bind nothing and run
  on the server's own: a login shell per request would cost hundreds of milliseconds, and a
  kept session environment could go stale. They run the same git commands as before the
  interface (a unit test counts them). This rule is the local place's: at another place the
  host's layers mean nothing there, so a workspace there runs its git with the place's own
  environment, whatever it is given (the tests' container backend, docs/testing.md).
- Results are reported data: a path git printed is a `ReportedPath`, which the core shows,
  compares or gives back to the same workspace, never opens; it becomes a handle only
  through that workspace (`GitWorkspace.handle`, of its own place), so a path printed at one
  place is never opened at another. The providers' look-ups (`gitpaths.rev_parse`, typed
  `ReportedPath`) run inside `materialize`, at the agent's place. What must open such a path
  (the common folder's `info/exclude`, the worktree lock's name, a leftover worktree's
  status and removal) is done inside the implementation. The providers still write the
  paths they look up into their CLI's trust entry or sandbox list.
- The rule is a test (`tests/test_git_workspace_imports.py`): no module but
  `git_workspace.py` imports `trusted_git`, and no module but those two starts a git
  process, except `git --version` and the modules of no session's repository, each with its
  reason: the git cache of kits and packs, a clone, a folder's setup and a new folder before
  any session, and the read-only agent's fingerprint on the agent's side.
- Nested submodules are walked with no depth limit: the cost grows with their number
  (about 3.5–5 ms each on Linux, by git version), not their depth, and a bound would hide a deep change from the
  finish.

- Every command: `--no-optional-locks`, but `status`, which stores the index it refreshed
  as git's own does (on the replaced folder below, where no hook and no fsmonitor runs;
  without it the work view read every racy file again on each request), and `-c` overrides on the command line, which win over the repository's config and the
  environment's `GIT_CONFIG_*` and reach the git processes git starts itself:
  `core.fsmonitor=`, `core.hooksPath=/dev/null` (no hook of a hooks folder runs, the
  repository's own included), `core.pager=cat`, `core.editor=:`, `sequence.editor=:`, `diff.external=`,
  `log.showSignature=false` (no `gpg.program`), and the network's `core.sshCommand=ssh`,
  `core.askPass=`, `credential.helper=`, and every transport refused (`protocol.allow=never`
  and `protocol.<file|git|ssh|http|https|ext>.allow=never`, as a protocol's own key in the
  repository's config beats `protocol.allow`): a partial clone fetches a missing object on
  any command that reads one, by its remote's `uploadpack`, a program the config names.
  So in a partial clone LADO's git reads only the objects there; a worker's new worktree
  needs the content of every file of its commit (a clone made with `--filter`, whose
  checkout fetched only some, gets git's `unable to read` error: fetch the rest by hand,
  or use a full clone).
- The commands that read or write file contents or change a ref, `status`, `reset`,
  `worktree add` and `remove` and `branch` (but `--list`), run with `GIT_COMMON_DIR` on a folder made for the call (a private temporary folder,
  removed after it, also after a failure): the real common folder's entries linked but its
  `config`, `config.worktree`, `hooks` and `info/`; an empty `hooks/`; `info/exclude`
  linked (LADO's own ignore lines); a config of the real one's keys in `ALLOW` only (case,
  Unicode, line endings, stat, sparse checkout, index, object and ref format), read by
  Python without its includes; with `extensions.worktreeConfig` on, the same keys of the
  worktree's own `config.worktree` too (sparse checkout keeps its keys there). A filter
  driver's name is the agent's choice, so no fixed key switches it off, and git 2.54 runs
  the hooks its config names (`hook.<name>.command`), which `core.hooksPath` does not
  reach; in that folder neither exists, whenever the agent writes it. What git's branch
  commands write to the config lands in the replaced one, so LADO carries it to the real
  config: a deleted branch's `[branch "<name>"]` section is removed, a new branch's keys
  (its upstream, by `branch.autoSetupMerge`, which `ALLOW` keeps) are written. The
  folder is built from files, without a git process: on macOS each costs ~12 ms. A key
  left out of `ALLOW` is ignored by those commands, never run; `extensions.worktreeConfig`
  is left out, as it would make git read the worktree's own `config.worktree`.
- A new worktree is added without a checkout (`worktree add --no-checkout`, holding the
  worktree lock), then checked out by `reset --hard`, both on such a folder; the new
  worktree's `.git` and its entry under the real `worktrees/` are then written again to
  name each other by real paths, and the allowed keys of the repository's own
  `config.worktree` are copied to it (git copies that file only with the extension in
  force). A failed step removes the worktree and the branch the call made. `worktree remove` keeps git's own
  refusal of a worktree with changes.
- Submodules: git's look into one would start a `status` there with the submodule's own
  config, so LADO's `status` passes `--ignore-submodules=dirty` and, when the worktree has a
  `.gitmodules`, asks each checked-out submodule itself, on its own replaced folder; one
  with changes or untracked files adds ` M <path>`, as git's porcelain output marks it.
- What still runs: the user's global and system git config, a filter of it included (as
  `git lfs install` writes it). It is the human's own file; agents of the same OS user can
  write it too, which a later stage (agents as another user) closes with the rest of
  `$HOME`. A filter the repository's own config names (`git-crypt unlock`, `git lfs install
  --local`) no longer runs for LADO's git: a worker's new worktree gets those files as git
  stores them. Each start, new or resumed, warns once per such filter and says how to move
  it to the global config (`runtime.repository_filters`).
- Out of it: the human's own git in their checkout. It runs as the same OS user as the
  agents, so a setting planted there gains an agent nothing it could not do already; it
  matters once agents run as another user.

## Hook events by CLI

Each native hook event LADO reports, per CLI: its neutral event and class (`provider.events`,
`base.event_class`), how long the CLI waits for LADO's hook (`Provider.hook_limit`, which
`agent_client.deadline` counts a read-only agent's git snapshot against), what LADO prints
and what the CLI does with it, what the CLI does past the limit and with an empty output, and
where each fact comes from. Paths are under `src/lado/`; a fact of a CLI names its version,
how it was checked and, for this table's own checks, the date. "Smoke" is
`make test-smoke PROVIDER=<name>`'s session test (a local endpoint that answers 401, no
model). The first three columns are compared with the code by
`tests/test_providers.py::test_the_hook_event_table_of_each_cli_matches_the_code`.

LADO prints an output for a turn's end alone (`hooks.handle`, `hooks._idle`): the agent's
queue, where the provider can carry it (`deliver_on_turn_end`) and the CLI reads it
(`Event.output_ignored`); for every other event the hook prints nothing. Its longest work
inside a hook: Claude Code's session start waits for LADO's MCP tools at most 20 s
(`hooks.MCP_READY_TIMEOUT`), and a read-only agent's turn start and end take a git snapshot
of at most 2 s (`fingerprint.BUDGET`). So no hook but a test's has run past a limit, and
"past the limit" is checked only where a test made a hook sleep: the smoke's
`tests/smoke/test_hook_waits.py` (`hook_waits` below, each test named after the fact it
asserts), in a real LADO session whose hook of one event sleeps 15 s, under a limit of 3 s
that the test gives that event alone (Claude Code's `SessionEnd` and Codex's `Interrupt`
keep LADO's own), and Kilo's and OpenCode's plugin handler sleeps 15 s with no limit. It
asserts what each CLI was seen to do, so a new pin that changes it turns the smoke red. Run
on Linux (LADO's container, aarch64) on 2026-12-02 with Claude Code 2.1.295, Codex CLI
0.162.0, Kilo 7.8.8 and OpenCode 1.18.35, and in CI's smoke cells on Linux and macOS; run
again there on 2026-12-11 with Claude Code 2.1.295, Codex CLI 0.162.0, Kilo 7.8.40 and
OpenCode 1.18.35: all 19 passed, every time in its row within 0.1 s of the earlier run's, so
each row holds for those versions too. A
killed hook's output is never read, whatever it printed; LADO prints nothing in these rows.

### Claude Code

Limits: LADO writes a `timeout` for the turn-end hooks, 60 s
(`base.TURN_END_HOOK_TIMEOUT`), and for `SessionEnd`, 4 s (`claude.SESSION_END_TIMEOUT`,
`providers/claude._timeout`); every other hook gets Claude
Code's default, 600 s (`claude.HOOK_LIMIT`, read in the binary of 2.1.296,
`providers/claude.py:99`); a command hook's limit is its `timeout` in seconds, else that
default, on one path (`timeout ? timeout*1000 : <the call's default>`, read in the binary of
2.1.295), so a test's short `timeout` shows what happens at 600 s. `SessionEnd` is the
exception: at the exit, `/clear` and `/resume` Claude Code waits for its `SessionEnd` hooks
1.5 s when none sets a `timeout`, else for the largest, at most 60 s
(`CLAUDE_CODE_SESSIONEND_HOOKS_TIMEOUT_MS` replaces it; read in the binary of 2.1.295, and
seen at the exit by `hook_waits`). Past its limit Claude Code kills the hook's process,
discards its output and says so in its window (`<event> hook [<command>] timed out after
3s — output discarded`). The three `ASYNC` hooks run with `async: true`
(`providers/claude.py:77`): Claude Code does not wait for them.

| Native event | Neutral event | Class | Limit | Output | Past the limit | Empty output | Source |
|---|---|---|---|---|---|---|---|
| `SessionStart` | `session_start` | `needs_answer` | 600 s | none; the hook ends once LADO's MCP tools are listed (`hold_first_turn`), at most 20 s | Claude Code waits for the hook to its limit, kills it and goes on: a prompt typed meanwhile starts its turn then | the first turn starts when the hook ends | `hooks.py:218`; `providers/claude.py:19` (2.1.287, by hand); smoke, 2.1.295, 2026-11-30 (the agent idle after its start); `hook_waits::test_claude_code_kills_a_session_start_hook_at_its_limit_and_takes_the_first_prompt` (2.1.295, 2026-12-02: the prompt's turn 3.0 s after the hook's start, the hook killed at 3.0 s) |
| `UserPromptSubmit` | `prompt_submit` | `needs_answer` | 600 s | none; a read-only agent's hook takes the git snapshot first | Claude Code waits for the hook to its limit, kills it, and the prompt goes to the model as typed | the prompt goes to the model as typed | `hooks.py:235`; smoke, 2.1.295, 2026-11-30 (the human's message confirmed, then the turn at the endpoint); `hook_waits::test_claude_code_kills_a_prompt_submit_hook_at_its_limit_and_sends_the_prompt` (2.1.295, 2026-12-02: the request 3.1 s after the hook's start, the hook killed at 3.0 s) |
| `Stop` | `turn_end` | `needs_answer` | 60 s | the queue as `{"decision": "block", "reason": ...}`: Claude Code goes on with the reason as its next input, runs no `UserPromptSubmit` for it, and that turn's `Stop` has `stop_hook_active` | Claude Code kills the hook and goes on; a batch never printed is typed in | the turn ends; the agent is idle | `hooks.py:332`; `providers/claude.py:518` (2.1.291, by hand); `providers/base.py:870` (2.1.296, by hand, a hook that slept 20 s under a limit of 3 s) |
| `StopFailure` | `turn_end` | `notification` | 60 s | none: Claude Code ignores its output and exit code, so the queue is typed in | Claude Code does not wait for the hook: the turn has ended, and a prompt typed while it runs starts the next turn at once (its `UserPromptSubmit` before this hook's end); it kills the hook at its limit (finding 2 in Notes) | the turn ends on the error; the agent is idle | `providers/claude.py:48` (2.1.291, read in its binary); smoke, 2.1.295, 2026-11-30 (`authentication_failed` on the endpoint's 401); `hook_waits::test_claude_code_does_not_wait_for_a_stop_failure_hook_and_kills_it_at_its_limit` (2.1.295, 2026-12-02: the next prompt's hook 1.1 s after this one's start, a second after it was typed; this one killed at 3.0 s) |
| `SessionEnd` | `session_end` | `notification` | 4 s, the `timeout` LADO writes (`claude.SESSION_END_TIMEOUT`; without one Claude Code waits 1.5 s: finding 1 in Notes) | none | Claude Code waits for the hook to its `timeout`, kills it and exits | Claude Code exits (`/exit`: reason `prompt_input_exit`); with `/clear` and `/resume` it goes on in another conversation | `providers/claude.py:79` (2.1.287, by hand); without a `timeout` (2.1.295, LADO's config before the 4 s, 2026-12-02): the hook killed at 1.5 s, the process gone at 1.6 s; `hook_waits::test_claude_code_waits_for_a_session_end_hook_to_its_timeout_at_its_exit` holds the kill within 3.0 to 5.5 s of the hook's start (written; run by CI's smoke); `/clear` and `/resume` read in the binary of 2.1.295, not run |
| `PermissionRequest` | `waiting` | `notification` | 600 s | none | Claude Code does not wait for the hook: it shows its dialog at once, while the hook runs, and kills the hook at its limit | Claude Code shows its dialog | `providers/claude.py:35` (2.1.289, by hand); `hook_waits::test_claude_code_shows_its_dialog_during_a_permission_request_hook_and_kills_it_at_its_limit` (2.1.295, mode `default`, a scripted shell call, 2026-12-02: the dialog 0.0 s after the hook's start, the hook killed at 3.0 s) |
| `Elicitation` | `waiting` | `notification` | 600 s | none | Claude Code waits for the hook to its limit, kills it, then shows the form | Claude Code shows the MCP server's form | `providers/claude.py:35` (2.1.289, by hand); `hook_waits::test_claude_code_kills_an_elicitation_hook_at_its_limit_and_shows_the_form` (2.1.295, `tests/smoke/form_mcp.py` in the repository's `.mcp.json`, 2026-12-02: the form 3.1 s after the hook's start, the hook killed at 3.0 s; since LAD-402 the server is the lead's kit's, passing on 2.1.295 and on 2.1.346, 2026-12-21) |
| `PostToolUse` | `resumed` | `notification` | none: async (the Agent API's client gives it a notification's 2 s) | none | none to pass: Claude Code does not wait for an async hook, so the turn never waits for it | Claude Code goes on | `providers/claude.py:77`, `providers/claude.py:381` |
| `PostToolUseFailure` | `resumed` | `notification` | none: async (the Agent API's client gives it a notification's 2 s) | none | none to pass: Claude Code does not wait for an async hook, so the turn never waits for it | Claude Code goes on | `providers/claude.py:77`, `providers/claude.py:381` |
| `ElicitationResult` | `resumed` | `notification` | none: async (the Agent API's client gives it a notification's 2 s) | none | none to pass: Claude Code does not wait for an async hook, so the turn never waits for it | Claude Code goes on | `providers/claude.py:77`, `providers/claude.py:381` |

### Codex CLI

Limits: LADO writes a `timeout` for `Stop`, 60 s, and for `Interrupt`, 3 s
(`codex.HOOK_TIMEOUTS`, `providers/codex.py:90`); Codex gives every other hook 600 s, and
`Interrupt` and `SessionEnd` 1 s by default, at most 3 s (`codex._timeout`,
`providers/codex.py:1119`, read in its source and checked against the hashes 0.162.0 wrote).
`SessionEnd` is not used (`providers/codex.py:58`). Past its limit Codex kills the hook's
process and says so in its window ("Hook failed", "hook timed out after 3s", seen after a
`PostToolUse`); in every row below the hook was killed at its limit.

| Native event | Neutral event | Class | Limit | Output | Past the limit | Empty output | Source |
|---|---|---|---|---|---|---|---|
| `SessionStart` | `session_start` | `notification` | 600 s | none; LADO holds nothing there: Codex's first turn waits for its `required` MCP server `lado` by itself | Codex waits for the hook to its limit, kills it and goes on: `UserPromptSubmit` runs then | the first turn goes on; the hook runs only when the first input is submitted, just before `UserPromptSubmit` | `providers/codex.py:52` (0.162.0, by hand); the first turn's MCP wait in this document (0.162, by hand); smoke, 0.162.0, 2026-11-30 (the first input confirmed after the start); `hook_waits::test_codex_kills_a_session_start_hook_at_its_limit_and_takes_the_first_input` (0.162.0, 2026-12-02: `UserPromptSubmit` 3.0 s after the hook's start, the hook killed at 3.0 s) |
| `UserPromptSubmit` | `prompt_submit` | `needs_answer` | 600 s | none; a read-only agent's hook takes the git snapshot first | Codex waits for the hook to its limit, kills it, and the prompt goes to the model as typed | the prompt goes to the model as typed | `hooks.py:235`; smoke, 0.162.0, 2026-11-30 (LADO's first input confirmed, then the turn at the endpoint); `hook_waits::test_codex_kills_a_prompt_submit_hook_at_its_limit_and_sends_the_prompt` (0.162.0, 2026-12-02: the request 3.0 s after the hook's start, the hook killed at 3.0 s) |
| `Stop` | `turn_end` | `needs_answer` | 60 s | the queue as `{"decision": "block", "reason": ...}`: Codex goes on with the reason as its next input, with no `UserPromptSubmit`, and that turn's `Stop` has `stop_hook_active` | Codex kills the hook and goes on; a batch never printed is typed in | the turn ends; the agent is idle. Codex writes the turn's `task_complete` to its journal only after the hook's process exits: input typed meanwhile joins the ending turn and is lost, so LADO types nothing into it until the journal shows the turn closed (`Provider.turn_open`, above) | `hooks.py:332`; `providers/codex.py:583` (its comment names no version); `providers/base.py:870` (0.162.0, by hand, a hook that slept 20 s under a limit of 3 s); the order of the hook and `task_complete`: LAD-430's smoke on macOS (0.162.0, main run 50811748975: the input typed 3 ms before `task_complete`, never sent), `test_codex_turn_close` (fake-codex) |
| `Interrupt` | `turn_end` | `notification` | 3 s | none: Codex reads its output only for a message to the human, so the queue is typed in | Codex waits for the hook to its limit before it takes the next prompt, and kills it then | the turn ends (Esc, or a refused approval); the agent is idle; an Esc closes the turn in the journal by `turn_aborted` (reason `interrupted`; 0.162.0, by hand, 2026-12-21) | `providers/codex.py:64` (read in its source, `hooks/src/events/interrupt.rs`); `hook_waits::test_codex_kills_an_interrupt_hook_at_its_limit_before_the_next_prompt` (0.162.0, LADO's own 3 s, Esc at the approval dialog, 2026-12-02: a prompt typed 0.3 s after the hook's start submitted at 3.0 s, the hook killed at 3.0 s) |
| `PermissionRequest` | `waiting` | `notification` | 600 s | none | Codex waits for the hook to its limit, kills it, then shows its approval dialog | Codex shows its approval dialog | `providers/codex.py:76` (0.162.0, by hand); `hook_waits::test_codex_kills_a_permission_request_hook_at_its_limit_and_shows_its_dialog` (0.162.0, mode `default`, a scripted shell call that asks to leave the sandbox, 2026-12-02: the dialog 3.1 s after the hook's start, the hook killed at 3.0 s) |
| `PostToolUse` | `resumed` | `notification` | 600 s | none | Codex kills the hook at its limit, and the turn waits for it: an MCP tool's result goes to the model only once its hook ended, and the next tool's hook starts once this one ended. A shell's (`exec_command`) result went while the hook ran in most runs, once it ended in one: a race, not asserted | Codex goes on | `providers/codex.py:76` (0.162.0, by hand); `hook_waits::test_codex_kills_a_post_tool_use_hook_at_its_limit_and_holds_the_next_tool_for_it` (0.162.0, the scripted shell, then LADO's `list_agents`, 2026-12-02: the hook killed at 3.0 s, `list_agents`' hook at 3.0 s, its result at 6.0 s, on Linux and macOS; the shell's result at 0.0 s in LADO's container, on CI's Linux and in one macOS run, at 3.0 s in another) |

A turn that ends on a model or API error runs no hook in Codex (`providers/codex.py:64`).

### Kilo CLI and OpenCode

No limit: LADO's plugin (`providers/opencode_plugin.js:13`) waits for `lado hook` until it
exits, and the TUI plugin (`providers/opencode_tui_plugin.js:12`) does not wait at all;
`Provider.hook_limit` is None for both. Kilo and OpenCode share the plugins and the events
(`opencode_family.EVENTS`, `providers/opencode_family.py:46`); a fact checked on one of
them says so. Whether the CLI itself waits for the plugin's handlers, seen by `hook_waits`
with a handler that sleeps 15 s (Kilo 7.8.8 and OpenCode 1.18.35, the same on both,
2026-12-02; Kilo 7.8.40 and OpenCode 1.18.35, 2026-12-11):

- `chat.message`: each CLI waits for it to its end, 15 s seen: the turn's request reaches
  the model 0.2 to 0.6 s after the handler's end
  (`test_a_cli_of_lado_s_plugin_sends_no_prompt_before_its_chat_message_ends`). The plugin
  sets no limit, and neither CLI showed one of its own: with that test's handler sleeping
  180 s, past the CLIs' tool timeout of 150 s and LADO's long calls' 120 s, by hand on
  2026-12-11, the turn's request reached the endpoint 180.4 s after the handler's start on
  Kilo 7.8.40 and 180.2 s on OpenCode 1.18.35, each after the handler's end.
- `event`: neither CLI waits for it. A prompt typed while the `session.idle` handler sleeps
  starts its turn at once, and that turn's own `session.idle` reaches the plugin 1.3 s after
  the first (3.3 s on CI's macOS runner), while the first still sleeps: events reach the plugin's handler concurrently,
  not one by one
  (`test_a_cli_of_lado_s_plugin_takes_the_next_prompt_while_its_session_idle_runs`).

| Native event | Neutral event | Class | Limit | Output | Past the limit | Empty output | Source |
|---|---|---|---|---|---|---|---|
| `tui.ready` | `session_start` | `notification` | none: the TUI plugin starts the hook and goes on | dropped: the TUI plugin ignores the hook's stdout | no limit | the agent is ready | `providers/opencode_tui_plugin.js:15`; smoke, Kilo 7.8.8 and OpenCode 1.18.35, 2026-11-30 (the agent idle after its start, within 30 s) |
| `tui.silent` | `session_start` | `notification` | none: the server plugin's timer runs it 30 s after the plugin's start (`TUI_WAIT`) | dropped: nothing reads the timer's result | no limit | the agent is ready, with a note | `providers/opencode_plugin.js:76`, `providers/opencode_family.py:32` |
| `chat.message` | `prompt_submit` | `needs_answer` | none | dropped by the plugin | no limit: the CLI waits for the handler's end before the turn's request (180 s seen, by hand) | the message goes on to the model | `providers/opencode_plugin.js:99`; smoke, Kilo 7.8.8 and OpenCode 1.18.35, 2026-11-30 (the human's message confirmed, then the turn at the endpoint); `hook_waits` (above), 2026-12-02 and 2026-12-11 (Kilo 7.8.40); a handler of 180 s by hand, Kilo 7.8.40 and OpenCode 1.18.35, 2026-12-11 (above) |
| `session.idle` | `turn_end` | `needs_answer` | none | the queue as text: the plugin sends it as the next user message (`promptAsync`), for which `chat.message` runs; a refusal is `plugin.error` | no limit: the CLI does not wait for the handler; the next prompt starts its turn while it runs (finding 2 in Notes) | the turn ends; the agent is idle | `providers/opencode_plugin.js:146` (Kilo 7.8.3 and OpenCode 1.18.34, read in their bundles); smoke, Kilo 7.8.8 and OpenCode 1.18.35, 2026-11-30 (the turn ended on the endpoint's 401); `hook_waits` (above), 2026-12-02 |
| `permission.asked` | `waiting` | `notification` | none | dropped by the plugin | no limit | the CLI shows its dialog | `providers/opencode_plugin.js:112`; `providers/opencode_family.py:42` (Kilo 7.8.3, OpenCode 1.18.34) |
| `permission.replied` | `resumed` | `notification` | none | dropped by the plugin | no limit | the CLI goes on | `providers/opencode_plugin.js:112`; `providers/opencode_family.py:42` (Kilo 7.8.3, OpenCode 1.18.34) |
| `question.asked` | `waiting` | `notification` | none | dropped by the plugin | no limit | the CLI shows its question | `providers/opencode_plugin.js:112`; `providers/opencode_family.py:42` (Kilo 7.8.3, OpenCode 1.18.34) |
| `question.replied` | `resumed` | `notification` | none | dropped by the plugin | no limit | the CLI goes on | `providers/opencode_plugin.js:112`; `providers/opencode_family.py:42` (Kilo 7.8.3, OpenCode 1.18.34) |
| `question.rejected` | `resumed` | `notification` | none | dropped by the plugin | no limit | the CLI goes on | `providers/opencode_plugin.js:112`; `providers/opencode_family.py:42` (Kilo 7.8.3, OpenCode 1.18.34) |
| `dispose` | `session_end` | `notification` | none | dropped by the plugin | no limit | the CLI ends | `providers/opencode_plugin.js:165`; each CLI runs it at its own `/exit`, and LADO's hook in it records the agent's end ("its CLI exited"): `hook_waits::test_a_cli_of_lado_s_plugin_runs_its_dispose_at_its_own_exit`; when its tmux server is killed, as `lado stop` ends it, it starts `dispose` too, 0.0 to 0.6 s after, but LADO's hook in it may die with the CLI before it reaches LADO (in LADO's container it did reach it; on CI's Linux runner Kilo's did not): `hook_waits::test_a_cli_of_lado_s_plugin_starts_its_dispose_when_its_tmux_server_is_killed` (Kilo 7.8.8, OpenCode 1.18.35, 2026-12-02); at `/exit` each CLI waits about 5 s for `dispose`, not longer: with its hook sleeping 15 s both ended 5.2 s after `/exit` and the hook never reached its end (a probe, Kilo 7.8.8 and 7.8.40, OpenCode 1.18.35, LADO's container, 2026-12-21, LAD-382); see the note on the `dispose` tests' records below |
| `plugin.error` | `hook_error` | `notification` | none | dropped by the plugin | no limit | nothing: the plugin's own report that `promptAsync` failed | `providers/opencode_plugin.js:157` |

### Notes

- How Kilo ends its MCP servers when its tmux server is killed (`lado stop`), measured
  with a probe: a small MCP server in Kilo's config that answers `initialize` and
  `tools/list`, logs the time of its input's end and each SIGHUP, SIGTERM and SIGINT it
  gets, and exits on its own after 20 s; Kilo started in tmux, the probe seen listing its
  tools, then `tmux kill-server` (task LAD-338). On Linux (Kilo 7.8.8, LADO's container) Kilo
  closes their input about 20 ms later, and 0.3 s after that SIGHUP comes, sent to the
  whole session when its leader exits. On macOS 27.0 arm64 (Kilo 7.8.3, tmux 3.7c, three
  runs, 2026-12-01) it closes their input 66 to 189 ms later and no signal follows
  (SIGHUP, SIGTERM and SIGINT watched), though the server shares Kilo's session, process
  group and terminal. So the end of its input is the only sign of the CLI's exit an MCP
  server can count on, and `lado mcp` ends at it (see `lado.mcp_stdio` above). Kilo starts
  the plugin's `dispose` then, but LADO's hook in it may die with Kilo before it reaches LADO
  (row `dispose` above).
- The two `dispose` tests failed now and then on CI (about eight times in two weeks, Kilo 6,
  OpenCode 2; LAD-382), and their logs could not say why. Of the three kept: at OpenCode's
  `/exit` the window still showed `/exit` in the input, so the Enter that `tmux.send_text`
  sends after the text was lost and the CLI never began to exit; at Kilo's killed tmux server
  no cause could be read; the third was an error of the teardown's `tmux.kill_server`, which
  met a server ending by itself (fixed). So the tests now record each step of the agent's
  end: the CLI's pane process and its descendants, the plugin's `dispose` called and
  returned (marked by a wrapper around LADO's plugin that the test writes, the plugin itself
  untouched), the hook's start and end marks and LADO's record. A failure names the first
  step that never came, or says that all came, late; at `/exit`, a command still seen unsent
  after 3 s gets one more Enter, said in the output. The timings of every run, green or red,
  go to the smoke cell's JUnit report (docs/testing.md); `DISPOSE_WAIT` (10 s) changes only
  on a "slow" verdict seen there. In LADO's container both CLIs called `dispose` 0.1 to
  0.8 s after `/exit` or the kill, and their process ended 0.2 to 3.0 s after; on CI's
  Ubuntu runner (five runs of each cell, Kilo 7.8.8, OpenCode 1.18.35, 2026-12-21) 0.04 to
  0.66 s and 0.26 to 1.32 s, LADO's record at most 0.93 s after, no second Enter.
- Two neutral events have no row: `conversation_start` and `conversation_end`. For these
  CLIs only a payload gives them (Claude Code's `SessionStart` and `SessionEnd` with the
  source or reason `clear` or `resume`, `providers/claude.py:488`), and the class goes by
  the native event, so they take `SessionStart`'s and `SessionEnd`'s. Their entries in
  `base.EVENT_CLASSES` stay: every neutral event has a default class, and a provider may
  map a native event straight onto either, as the integration tests' fake agent does.
- The class goes by the event, not by the role: `event_class` takes no agent. A turn's
  start (`prompt_submit`) needs an answer for every agent, though only a read-only agent's
  hook does work the CLI waits for (the git snapshot); for any other agent that hook only
  records that it is busy.
- The Agent API's protocol ([`openspec/specs/agent-api`](../../openspec/specs/agent-api/spec.md), "The protocol leans on no fact of a
  CLI nobody checked") was built to rely on none of these facts: its client ends before any
  limit, and an agent's end is known from its window. They are checked now (`hook_waits`
  above): what a CLI does past a hook's limit (every row but Claude Code's and Codex's
  `Stop`), whether Kilo and OpenCode wait for their plugin's `chat.message` and `event`
  handlers, and whether they run `dispose` at their exit. Two of them change what the
  protocol's design must hold:
  1. Claude Code's `SessionEnd` had 1.5 s, not the 600 s of `Provider.hook_limit`, as LADO
     wrote no `timeout` for it; a notification's one attempt of 2 s ("A notification never
     waits for the server") would have been killed before its own deadline. Resolved: LADO
     writes a `timeout` of 4 s for it, `hook_limit` gives 4 s, and the client's deadline is
     4 s less the reserves, 2.5 s, so the attempt of 2 s fits. The agent's end itself is
     still known from its window.
  2. A turn's end can reach LADO after the next turn's start: Claude Code does not wait for
     `StopFailure`, nor Kilo and OpenCode for the plugin's `session.idle` handler, and a
     prompt typed meanwhile runs its turn-start hook at once. The protocol orders a
     launch's queued entries by their written times ("A hook tells its age, never its
     clock"), not its live events. Resolved: a turn-start hook records when it began
     (`agents.turn_at`: the server's clock less `Lado-Age`), and a turn's end whose hook began before it changes nothing but one
     line in `hooks.log` (`hooks._late`): the agent stays busy, its queue waits for the
     running turn's end, and its error plans no resume and is told to no one. Only a
     turn's end is checked: the hooks a CLI waits for cannot be overtaken by the turn they
     start. A turn's end from the on-disk queue takes part in that order too: the server
     dates a queued batch by its read, keeping the client's spacing between its entries, so
     one whose hook began before a live turn start is late as well.
     Caused by hand on 2026-12-11 in LADO's container (the smoke's session, the endpoint's
     401 ending each turn at once): in 5 rounds of a prompt typed as soon as the turn's
     request reached the endpoint, no end came late on its own. With LADO's database held
     for 1.5 s from that moment, so that the turn's end and the next prompt's start waited
     for it together, the end came late in 4 of 5 rounds on Kilo 7.8.40 and 3 of 5 on
     OpenCode 1.18.35; on Claude Code 2.1.295 the hold alone never reordered them (5
     rounds), and with the `StopFailure` hook's process also stopped (SIGSTOP) until the
     next prompt's hook had run, it came late in each run's first round (2 of 2; in the
     later rounds the hook had ended before it could be stopped). Each time `hooks.log` had
     the one line (0.07 to 0.46 s earlier) and nothing else changed: the agent's status
     came from the running turn alone.
  The rest holds the design: every hook a CLI waits for is killed at its limit with its
  output discarded, so the client's retries within the limit are right; Kilo and OpenCode
  wait for `chat.message` to its end with no limit of their own seen (180 s), so the
  client's own cap of 10 s is that hook's bound; `dispose` starts at both ends seen, but
  at `lado stop`'s its hook may not reach LADO, so the agent's end is rightly known from
  its window.

## LADO's tool timeout

A long call of LADO's tools (`finish_worker`, `spawn_worker`, `flow_start`,
`flow_cancel`) is polled by
`lado mcp` up to
its deadline, 120 s from the call ([agent-api.md](agent-api.md), "A long call: its operation
polled"). Each CLI bounds a call of an MCP tool by a timeout of its own, so LADO writes one
for its own server, 150 s (`providers/base.TOOL_TIMEOUT`: the longest deadline plus 30 s), in
the config it already makes for the agent. A kit's servers get none.

| CLI | Where LADO writes it | Without it | With it |
|---|---|---|---|
| Claude Code 2.1.295 | `timeout` (ms) of `lado` in the `--mcp-config` file: 150000 | a call held 90 s is answered, in `-p` and in the TUI; the TUI neither sends it to the background nor cuts it as idle | 90 s answered; `timeout: 20000` cuts at 20 s ("timed out after 20s") |
| Codex 0.162.0 | `tool_timeout_sec` of `mcp_servers.lado`: 150 | a call held 200 s is answered (`codex exec`) | 90 s answered; 20 cuts at 20 s ("timed out awaiting tools/call after 20s") |
| Kilo 7.8.40 | `timeout` (ms) of `mcp.lado`: 150000 | cut at 60 s ("MCP error -32001: Request timed out"), the server told `notifications/cancelled` | 90 s answered |
| OpenCode 1.18.35 | `timeout` (ms) of `mcp.lado`: 150000 | cut at 60 s, as Kilo | 90 s answered |

Checked by hand in LADO's container on 2026-12-10 (task LAD-388), each CLI on a model with a
stdio MCP server whose one tool answered after 90 s (200 s for Codex without the key),
configured as LADO configures its `lado` server. Kilo's and OpenCode's `timeout` also bounds
their other requests to the server (the tool list at the start); `lado mcp` answers those
within its own 10 s or exits.

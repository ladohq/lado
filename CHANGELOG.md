# Changelog

## 0.53.0 (unreleased)

### Fixed

- **Agents' git settings no longer run as LADO.** Settings, hooks and filters in a repository,
  its own hooks too, no longer run when LADO shows, starts or finishes a worker's work; a filter
  set only in the repository's config is named at start ([docs/install.md](docs/install.md)).
- **The UI reaches a session started on another tmux socket.** Messages, answers to questions
  and the agent's terminal now reach a session whose `LADO_TMUX_SOCKET` differs from the UI
  server's, and its terminals close where they were opened.

### Upgrade

- **`LADO_AGENT_API` no longer does anything.** Every agent reaches LADO through its server
  now; if your shell's profile sets the variable, you can remove it.
- **Update with `lado update` or the UI.** After an upgrade made another way while sessions
  ran, restart them (`lado stop`, then `lado start`) ([docs/install.md](docs/install.md));
  `lado start` and `lado attach` restart a LADO server of another version still running,
  and `lado doctor` warns about one.

## 0.52.0 (2026-12-23)

### Improved

- **LADO's server now runs whenever a session does.** Started by itself in the background, it
  takes the agents' hooks and tools: one stuck session no longer slows the others, and agents of
  new Claude Code versions start sooner. For now `LADO_AGENT_API=inprocess` brings the old way back.
- **`lado server stop` no longer stops a server your sessions need.** It names the running
  sessions and stops nothing: `lado stop --all` stops everything, `lado server stop --force`
  stops the server anyway.
- **`lado ui --host` and `--port` move a running server.** It restarts on the address you
  give, even while agents work, instead of asking for `lado server stop` first; "Open LADO
  on another device" shows `lado ui --host 0.0.0.0`.
- **When LADO cannot open its database, the error says why.** A rare "database is locked"
  or "disk I/O error" now ends, on Python 3.11 and later, with SQLite's exact cause, which
  database files there are and which programs have the database open.
- **The supervisor's list of models answers at once.** LADO keeps each agent CLI's list
  between calls and reads the missing ones together, so only the first call waits, for the
  slowest CLI; a CLI's update, login or settings change shows at the next call.
- **LADO uses several times less CPU at rest.** The LADO server, and with
  `LADO_AGENT_API=inprocess` each session's background loop, no longer reopens its database a
  few times a second per session; messages, retries and notices keep their timing.

### Fixed

- **A message to a Codex agent just as it ends its turn is no longer lost.** It could vanish,
  with the agent shown "busy" until you typed in its window; LADO now waits until Codex has
  closed the turn, at most a couple of seconds, and then types the message in.
- **Workers started at the same time all start.** A supervisor starting several workers or
  runs at once could get one refused with git's "failed to read .git/worktrees/…/commondir";
  LADO now makes their folders one after another.
- **LADO's server starts reliably on a busy computer.** `lado ui`, `lado start` and your
  agents could now and then fail to start it ("the LADO server ended as it started"). A second
  `lado server` while one runs is now refused after up to 2 s instead of at once.
- **A Claude Code agent sees its kit's tools from the first turn again.** Claude Code 2.1.346
  and later hid the tools of a kit's MCP servers behind its tool search, and a weaker model
  could work as if the kit gave it none; LADO now has them loaded up front, as its own.
- **`lado log … | head` and other commands piped into a reader that stops early end quietly.**
  As standard tools do, with no traceback and no false error in LADO's error journal; the
  exit code is 141, as theirs.
- **`lado stop` no longer fails with "its loop did not end" on a busy machine.** The stop,
  `lado stop --all` and the UI's Stop now wait out a session's background loop that ends a few
  seconds late; a loop that really does not end is reported after about 16 s.
- **LADO's first start no longer fails now and then on its new database.** When two LADO
  programs opened it at the same moment, one could stop with "disk I/O error" or "database is
  locked"; the second now waits until the first has made the database.
- **`lado uninstall` no longer fails when LADO's tmux server is ending by itself.** Run just
  as the last agent's window closed, it stopped with "server exited unexpectedly"; it now
  takes that server as gone.
- **Check again in the model settings always hands the focus to the model field.** Pressed
  right as the warning "LADO cannot check" showed, it could leave the focus on the page when
  the list then read; the focus now moves to the field every time.
- **Two LADO servers started at the same moment both start.** One of them could end at its
  start with "Address already in use", and the session that started it failed; it now takes
  the next free port.
- **A session started right after LADO's container starts keeps its supervisor.** The
  container's start took a session started in its first seconds for one to resume and left it
  with no agents; it now resumes only the sessions that ran before it.
- **`lado update` and `lado server stop` no longer refuse when the server's stop hangs.**
  The LADO server now ends itself at most 8 s after it is told to stop, and writes what it
  was stuck on to `server.log` and the error journal, so `lado bug-report` carries it.
- **An agent resumed by the update from 0.51.0 gets LADO's tools.** One that started while
  the update moved the LADO server to its port lost them, and a false "LADO server could
  not be reached" came; LADO's tool server now waits for the moved server.
- **LADO finds its own server behind a proxy.** With `HTTP_PROXY` set and no `NO_PROXY` for
  127.0.0.1, `lado start` and `lado ui` no longer wait in vain for the LADO server they
  started: LADO asks it directly.
- **No 20-second turns while LADO updates or uninstalls.** An agent's hooks no longer wait
  for a server LADO keeps down; a killed server's socket is removed, and `server.log` loses
  its "transport write blocked" warnings.
- **No false "LADO server could not be reached".** A server that answered a hook late, or
  was just starting, no longer gives it; only events waiting over a minute do. Nor does a
  session's start, for which `lado server` starts 0.2 to 1.2 s later and holds about 27 MB more.
- **`lado server` over a running server says what works.** It names `lado ui`, or the
  `lado ui --host … --port …` that moves the server, and `lado server stop`, or, while
  sessions need the server, those sessions and `--force`.
- **`lado update` resumes each session in the mode it was started in.** A session started
  with `LADO_AGENT_API=inprocess` comes back in it, and the others after the LADO server,
  wherever the update ran from; the command to resume one by hand names the mode when needed.
- **`server.log` tells who started a server and which warnings are its own.** A server
  `lado update` brings back ends its start line `started by update`, and a server's
  warnings, such as "open to other machines", now follow its own start line.
- **LADO finds a session on the tmux socket it was started on.** From a shell with another
  LADO_TMUX_SOCKET, `lado ls` shows it running `(tmux socket lado-dev)`, `lado stop` stops its
  agents, `lado attach` and `lado update` reach it, and `lado start` refuses a second copy.
- **The web UI's Finish uses your session's environment.** Finish, and a gate's answer that
  ends a run, run git with the session's PATH, home and git settings, not the LADO server's.
  A second finish of a worker while the first still runs is refused.
- **A message to a closed window is always refused.** It no longer answers "sent" now and
  then, when LADO's background pass took the message first: the sender and the human get
  "the window is closed" at once.
- **Stopping one session no longer stops the LADO server for the others.** A server an
  agent started is no longer that agent's child process, and one killed right after its
  start comes back within the agents' wait.

### Docker image

- **Agents in Docker run on Node 26.** The image moves from Node 22 to Node 26, the current
  long-term release, supported until April 2029. A repository that needs another Node runs
  it with `mise exec node@22 -- ...` ([docs/install.md](docs/install.md)).

### Upgrade

- **In Docker, reinstall npm packages with native modules.** Packages agents installed with
  `npm install -g` in the container, and `node_modules` built there, may fail to load on
  Node 26: reinstall them or run `npm rebuild` ([docs/install.md](docs/install.md)).

## 0.51.0 (2026-12-10)

### Improved

- **The LADO server refuses a temporary folder that is not yours.** lado server (and lado
  ui, which starts it) now keeps a folder /tmp/lado-<uid> for its agents' connection and
  stops with its path when that path is a link, a file or another user's folder: remove it
  and start again.
- **Agents' hooks start faster.** Each hook no longer loads LADO's whole command line: on
  Linux a hook took 72 ms instead of 82 ms (median of 20). Agents get it at their next
  start; Claude Code now gives LADO's exit hook 4 s instead of 1.5 s.
- **`lado doctor` shows the LADO server.** A new line says whether the server runs and its
  Agent API answers: for information by default, a failing check when agents use the server
  (`LADO_AGENT_API=server`), where LADO now also starts the server itself when it is down.
- **Agents ask each question in its own ask_human call.** The tool now tells agents so, and
  the human sees all of an agent's questions in one card and answers them together.

### Fixed

- **The web UI says why it cannot do what you asked, not "Internal Server Error".** A start
  or resume when the LADO server finds no tmux names that, and a message to an agent whose
  window was closed says so; neither goes to LADO's error journal as a bug.
- **The web UI of a new install opens again.** An install made after 2026-12-04 answered
  every request with "Internal Server Error": a new release of a library FastAPI uses broke
  it; LADO now keeps the version that works.
- **An agent stays busy when its previous turn's end arrives late.** A turn's end that
  reaches LADO after the next prompt started no longer marks the agent idle or types
  messages into its running turn.
- **A message is no longer typed again and again into an agent whose hooks LADO refuses.**
  When LADO's agent key is gone or cannot be read, the agent's messages now fail at once,
  their senders are told, and the feed says how to go on: `lado stop`, then `lado start`.

## 0.50.0 (2026-12-02)

### Improved

- **LADO's folder is closed to other users of the machine.** `~/.lado` is now 700 (`lado
  start` closes an open one), new `lado.db` and server files 600. To read it from another
  account, run the command as LADO's user: `sudo -u <user> ls ~<user>/.lado`.

### Fixed

- **LADO no longer copies your GitHub login.** A new LADO folder gets no github.com git server
  on its own: add it in Settings → Git servers. A github.com taken over before stays.
- **New session no longer starts a team that cannot commit.** In a repository, a project's
  repository or a clone where nobody signs commits, the window and `lado start` now ask for
  the commit author first, as for a new folder.
- **Resume no longer brings back a team that cannot commit.** Where nobody signs the agents'
  commits, Resume and `lado start` ask for the commit author first; a session LADO resumes by
  itself keeps running, and its supervisor is told.
- **An agent attaches files only from its own folders.** `write_artifact` takes a file from
  the folder the agent was started in or its temporary folder, never from `~/.lado` or
  elsewhere; other paths are refused with that rule. Restart a running session to apply it.
- **Kilo and OpenCode no longer ask before writing to the agent's temporary folder.** An
  agent's `$TMPDIR` is its own, as its working folder is; other folders outside it are still
  asked about. Restart a running session to apply it.
- **No `lado mcp` left after its agent exits.** An agent stopped while LADO's tools were
  still loading, or during a tool call, could leave its `lado mcp` running on macOS; it now
  ends as soon as the agent lets go of it.
- **On a phone, the guide no longer hides Add server under its card.** When Model servers'
  form grew under the guide's card on a slow phone, it now scrolls clear of the card.

### Upgrade

- **From a version before 0.48.0: add github.com yourself.** Your GitHub login is no longer
  moved into Settings → Git servers: add github.com there with a token after the update
  ([docs/install.md](docs/install.md)).

## 0.49.0 (2026-11-26)

### New

- **Start a project without a terminal.** Set the name and email agents commit with in
  Settings → Git servers (or `lado git-server author --name … --email …`): a new project and
  every repository use it, your git settings untouched. Needs git 2.31+.
- **A commit author per project.** On the project's page (or `lado project author <id>`):
  its agents commit with it in every repository of the project, over a git server's author.
- **A guide for the first start.** A fresh LADO shows where to connect an AI model, set the
  commit author and start a session, then a tip the first time you meet a screen. Not now
  closes it; Help → Getting started shows it again. `LADO_GUIDE=0` (Docker: `.env`) hides it.

### Improved

- **Agents start sooner.** An agent's first turn no longer waits about a third of a second
  for LADO's tools to load, once an agent of the same kind has started on this version. Not
  yet with Claude Code 2.1.332 and newer: their first turn is as fast as before.

### Fixed

- **Nothing jumps at the bottom of Model servers.** Closing Add server, Change or Remove at
  the very end of Settings → Model servers or Git servers keeps the server where it was; a
  blank space left below goes as you scroll up.
- **Clearing the last commit author says agents cannot commit.** `lado git-server author
  --clear` and `lado project author <id> --clear` no longer promise commits when nobody is
  left to sign them: they say so, where, and how to set an author.

### Docker image

- **Git's name and email are optional in `.env`.** Without `LADO_GIT_NAME` and
  `LADO_GIT_EMAIL` agents commit as the commit author set in Settings → Git servers; the
  log's warning names that page.

### Upgrade

- **Running sessions restart with the update.** `lado update` stops and resumes them; after
  an update made another way, restart them yourself.

## 0.48.0 (2026-11-21)

### New

- **Your own GitLab, GitHub or GitHub Enterprise server.** `lado git-server add <address>
  --token` checks the server and keeps your token; agents and LADO then clone, push and run
  `gh` there without a password, `git@…` addresses included. Needs git 2.31+. Also in Settings
  → Git servers, which shows the token page with the rights the token needs.
- **github.com in Settings → Git servers.** The GitHub login agents used (`GH_TOKEN`, or `gh
  auth login`) is moved there once, at the first start of this version; `lado doctor` says so.
  From then on a `GH_TOKEN` or `gh` login outside LADO is not used: change it in Settings.
- **Your commit name and email per git server.** `lado git-server author` or Commit author in
  Settings → Git servers: agents commit to that server's repositories with this name and
  email, and elsewhere as before. Your global git settings stay untouched. Needs git 2.36+.
- **Check a git server again.** `lado git-server check <address>` or Check in Settings → Git
  servers says in one line whether the saved token still works and has the rights agents need
  to clone and push; a token without them is saved with a warning. Replace token on its row.
- **`lado doctor` checks your git servers.** One line per saved server says whether its token
  still works, all asked at once; a server that does not answer is a warning, never a failure.
- **A failed clone says which git server to check.** When a saved server refuses the token,
  the clone names it and how to check it; a host not in the list that asks for a login,
  github.com too, suggests adding it. In New session a button opens Settings → Git servers.
- **Trust your company's git server.** When a server's certificate is signed by your company,
  Check in Settings → Git servers shows it with its fingerprint: Trust it, and LADO and agents'
  git trust it for that server only. A file from IT: `lado git-server certificate`.
- **Agents open GitLab merge requests with glab.** Each agent's `glab` is signed in to your
  saved GitLab servers with their tokens and certificates; your own glab login stays yours.
  Make the token with the scope `api`; Check, Add and Replace token say when it lacks it.
- **Agents know their repository's server.** Every agent is told on which saved server its
  repository is and which tool goes with it (`gh` or `glab`), so kits need not say it. A
  missing or too old tool is said at the start and by `lado doctor`; the agent starts anyway.
- **A guide to connecting your git server.** [docs/git-servers.md](docs/git-servers.md) walks
  you in plain words from making a token to agents that push: which rights to tick, what each
  answer of Check means and what to do, and your company's certificate.

### Fixed

- **An open tip or menu follows its button.** When the window is resized or a phone is
  turned, an open ⓘ tip or menu moves with its button instead of staying where it was.
- **A kit chip stays put when you change Where.** In New session a kit chip no longer loses
  its version for a moment, so its × does not jump away from your finger.
- **Where shows the last place after an early close.** New session closed before its recent
  places came, on a slow network, opens again on the last place, your task kept, instead of
  `Choose a place` until a reload.
- **The kit advice fits New session.** A start refused for a skill or command a kit expects
  says to add a kit that provides it, or to start without that kit, not to use `--kit`.
- **Claude Code's auto mode in words.** Permissions shows it as `Let Claude judge the risk`;
  `manual` is no longer a row: Claude Code takes it as `Ask before changes`, and so does LADO.

### Docker image

- **No ssh in LADO's container.** Agents in Docker have no ssh, to other machines neither:
  git goes over https with the tokens of Settings → Git servers, `git@…` addresses included.
  `LADO_SSH_AGENT` in `.env` is no longer used; the installer no longer asks for it.
- **glab in LADO's image.** GitLab's CLI 1.130.0 is in the image, its update check and usage
  statistics off. Outside Docker install glab 1.114.0 or newer yourself.

### Upgrade

- **Running sessions restart with the update.** `lado update` stops and resumes them; after
  an update made another way, restart them yourself.

## 0.47.0 (2026-11-15)

### Fixed

- **New session fits a phone.** Its fields and buttons are easy to tap, a short model name is
  no longer cut, and a model's server that does not answer is marked as the refusal under it;
  a start refused for its model says so once, under Model.
- **An agent that skips a message's text is told so once.** An agent that ends its turn
  without reading the text of a message it got (a step, your request, a report) gets one
  reminder from LADO to read it, so a weak model does not lose what it was asked.
- **New session no longer takes the focus away from you.** When the recent places come late,
  a field or button you already moved to keeps the focus, and what you type stays there; Where
  still shows the last place.
- **A worker told not to commit leaves its work uncommitted.** Workers still commit on their
  branch by default, but a task that says "Do not commit" now wins over that.
- **A refused new session leaves no empty folder behind.** New empty folder, Set up, `lado
  start --new` and a clone in the terminal check the whole session (its kits too) before they
  make a folder, a repository or a clone; a late refusal removes the unused folder it made.
- **Claude Code's login checks what you paste.** A string that is no subscription token or API
  key, or one of the other kind, is refused with what to paste instead, rather than shown as
  logged in until an agent fails.

### Upgrade

- **Running sessions restart with the update.** `lado update` stops and resumes them; after
  an update made another way, restart them yourself.

## 0.46.2 (2026-11-12)

### Fixed

- **Agents on weak models answer you in the chat.** Every agent is told you do not see its
  terminal, and your message says how to answer it; an answer left in the terminal gets one
  reminder, and "replied only in its terminal" shows only if the reminder did not help.
- **A clone into a folder LADO may not look into is refused on Python 3.14 too.** There it was
  taken for a new folder, and the clone failed later.

## 0.46.1 (2026-11-11)

### Fixed

- **Agents no longer overwrite each other's drafts.** Each agent keeps its temporary files in a
  folder of its own, Claude Code's scratchpad too, so two agents that write a draft of one name
  each keep their own.
- **A broken session stands out in the session list.** A session whose tmux session is gone or
  whose loop does not run says so on its row in red after a red dot, as in its head, not in grey.
- **The Mac installer waits for a Docker Desktop that is still quitting.** Run right after
  Docker Desktop's Quit, it starts Docker Desktop once it has quit and installs, instead of
  stopping after 2 minutes.
- **The note under Model names the server model the field took.** In New session, a change of
  Agent to a CLI that is not logged in and takes its one server model no longer says the model
  went back to the default.
- **Model ids in the mono face, and the model picker's highlight stays put.** Model ids and
  servers' addresses show in IBM Plex Mono as designed; after a failed read of the list the
  highlighted model stays highlighted, so Enter picks the one you pointed at.
- **A session's scrolled tabs keep their tab in view.** When the tabs change width, as the
  font arrives or the window is resized, the tab you reached with Tab, or the one shown, no
  longer stays half under the fade with › showing.
- **`lado stop` returns once the session has fully stopped.** `lado stop s && lado start s`
  leaves the session running with one loop, and a LADO home deleted right after a stop stays
  deleted.
- **`lado doctor` no longer takes `.DS_Store` for an agent's folder.** Files and hidden names
  under `~/.lado/agents/` are not listed as left by agents, nor offered for removal.

## 0.46.0 (2026-11-11)

### New

- **The session's name beside Task, made from the task.** New session names the session after
  a tracker key in the task (`Fix LAD-263 …` gives `lad-263`), else after the place, until you
  type your own name, which is kept as typed
  in the session list; empty the field to get LADO's name back.

### Improved

- **A project's session name says a repeated name once.** The repository `lado` of the project
  `lado` gives the session `lado`, not `lado-lado`, also for `lado start --project`; resume an
  older `lado-lado` by its name.
- **New session reads more easily.** Where shows each place on one line, and Team says Kits, as
  the Kits page does.
- **The waiting card looks as in 0.44 again, with fewer words.** The question stands on top, only
  the report scrolls, and the supervisor's recommendation shows a few lines you can make taller;
  documents show their titles. Needs you and a run's page in Flows show the whole card. On a
  choice gate a click picks an option and Send answers, so a slip sends nothing.
- **Hovering a session no longer covers the chat.** A session in the list shows no card under
  the pointer; an icon of the folded list shows only the session's name and state. The rest is
  in the details that the session's title opens.

### Fixed

- **Codex agents run on the model you chose.** A Codex agent runs on the model chosen in LADO or
  in your Codex config even when the repository's `.codex/config.toml` names another, and shows
  the repository's model from the start when nothing else names one.
- **A stopped session resumes on its own agent CLI and model.** New session no longer offers
  Resume beside a stopped session: it starts a new one; resume the stopped one from its page or
  the session list.
- **`lado doctor` says which agents start without a login.** For Claude Code
  or Codex not logged in, it says that their agents on your model server's models start and
  where to log in for their own models, no longer that every new session is refused.

## 0.45.0 (2026-11-09)

### New

- **Run agents on your own model server.** Save LM Studio, Ollama or another server and tick its
  models: OpenCode, Kilo CLI, Claude Code and Codex agents run on them, Claude Code and Codex with
  no login, your keys kept off the server. [docs/install.md](docs/install.md#the-agents-variables)
- **Run agents on a cloud provider.** Its address and key are enough for any agent CLI: agents
  know the model's limits and compact in time, and a refusal reads in plain words, with no key.
  [docs/install.md](docs/install.md#a-cloud-provider)
- **Model servers in Settings.** Add, change or remove a server, checked as you type, tick and
  rename its models, undo a removal; an agent CLI that cannot run a model there is greyed out
  with why, e.g. Codex CLI on LM Studio.
- **Model servers in the terminal.** `lado model-server probe <address>` names a server's type,
  its models and the agent CLIs that can use them; `lado model-server add` and `lado model add`
  save them, and `lado doctor` checks the saved ones.
- **Choose the session's model.** The Model field of New session and `lado start --model` start
  the agents on a saved or built-in model, checked first; a resume keeps it. OpenCode and Kilo CLI
  list every saved model in `/model` beside their own.
- **A default model for each agent CLI.** Pick it on Settings → Agent CLIs or with
  `lado model default`: a session started without a model of its own starts on it.
- **See which model each agent runs on.** The agent's page shows its model and effort and where
  they came from; the Team tooltip and `lado ls` name the model.
- **Ask for a worker on another model.** The supervisor sees every agent CLI's models and starts
  a worker on the one you name; a server that does not answer or a missing model is refused at
  once, not at the worker's first turn.
- **New session starts where you worked.** The window opens on your last folder or project
  repository with the cursor in Task; Where lists your recent places, and the team is one line
  you open with Change. The rail's Launch is now New session.
- **Start in a folder of documents.** For a folder outside git, Set up and start saves its
  files as the starting point; secrets, files over 50 MB and other repositories stay out
  unless you tick them, and are written to `.gitignore`. Too big a folder is refused.
- **Settings in pages.** General, Agent CLIs, Model servers and Statistics each have a page
  beside a short list; old links still land on them. Help on the rail opens the documentation,
  GitHub and Report a bug; "Log in…" takes you straight to the CLI's login button.

### Improved

- **One word for what runs an agent: agent CLI.** The New session window's field is Agent and
  Settings' page Agent CLIs; permissions are named in each CLI's own words. `lado start
  --provider` keeps working.
- **New sessions take the agent you used last.** A folder with no sessions of its own takes
  the agent CLI of your last session, in New session and in `lado start`.
- **Resume or start fresh beside a stopped session.** When the place has a stopped session,
  New session offers Resume beside Start new session under a free name (`webapp-2`); the
  blue one follows whether you typed a task.
- **Statistics is a switch.** On Settings → Statistics it turns on and off like Browser
  notifications.
- **Small local models in OpenCode and Kilo CLI.** LADO reads the model's context from its
  server at each start, so agents compact in time; a model too small is warned about at the
  start. [docs/install.md](docs/install.md#what-to-expect-of-a-small-model)
- **OpenCode no longer stalls without internet.** Its first start on a model of a server takes
  seconds where it took over a minute.
- **A session's head is one line, with your team in it.** On every tab it shows the agents with
  their statuses; the folder, git, kits and Copy link are in Details, opened by a click on the
  title, and the chat gets the height back.
- **A session's page fits any window.** The chat never gets narrower than 420 px: the terminals
  and the list fold by themselves and come back when there is room. A tablet's page stands
  still with the composer in sight, and a window of 600 px or less gets the phone layout.
- **The card that waits for you always shows what you act on.** The recommendation, the
  choices and the buttons stay in sight and only the context scrolls; while you write your own
  answer, the composer folds into a line.
- **LADO tells you whether your decision got through.** When the connection drops, the Live
  mark warns and Approve, Send, Stop and the like wait. If it drops mid-click, LADO checks by
  itself once it can: the card goes, or the error says it was not delivered, with Retry.
- **A stopped session says so and offers Resume.** A bar with Resume session stands in the
  composer's place, the empty feed tells what it shows, and terminals stay folded, saying the agent
  is not running. Your terminals' layout comes back after Resume.
- **A session's card reads at a glance.** Its facts have labels, it names the project, says what
  to do with a stopped or broken session and opens beside the list, so the list stays in sight.
  The rows no longer count agents and show how long the session ran.
- **A session with many artifacts reads on one screen.** In a narrow column each artifact takes
  two lines instead of a card, and from 100 artifacts they go in groups by run that fold, Session
  first: open work stays open, finished runs fold, and your choice is remembered.
- **The artifact panel says things once.** A title equal to the document's first heading is not
  repeated, the pill says `session` or `step <name>`, and over the Artifacts tab the link reads
  Full page. On a phone the bar keeps Download, Copy link and a `⋯` menu with the rest.
- **Empty tabs say where their content comes from.** An empty Flows tab names the flows that can
  run, or says the session's kits have none; an empty Artifacts tab says what lands there.
- **A run says what it is about.** Its card and row show the first line of its task, a tooltip
  the rest of it, and an opened step shows how long it took and its note.
- **Stop no longer shows a button that is off.** With open runs, Stop and forget is gone and the
  popover says how to forget the session after stopping.
- **Errors and warnings look like what they are.** Each has a ground and an icon instead of a
  stripe on the left, errors in red and warnings in amber, in both themes; a failed sign-in and
  the kit windows' warnings too.
- **An agent's status reads the same everywhere.** The Agents tab, an agent's page and the
  update's list say `working`, `waits for you` and `in the background`, as the agent's popup does.

### Fixed

- **An OpenCode or Kilo agent takes a message right after its start.** It arrives as soon as
  the agent's input is ready, the agent shows `starting` until then, and "Open its terminal" no
  longer flashes up meanwhile.
- **An OpenCode agent on too small a model stops.** Its turn ends after three overflows of the
  model's context and the chat says why, LM Studio's text under it, instead of `busy` forever.
- **A failed turn is not called a reply.** A message whose turn ended on an error no longer shows
  "replied only in its terminal"; the next clean turn decides.
- **The supervisor no longer asks again for a report it already got.** A message that comes
  while an agent works reaches it at its next step, and no reminder goes to an agent that has
  not read it yet.
- **A message sent as the session stops says what happened.** Instead of Internal Server Error
  you read that it was not delivered, and your text stays to send after Resume. It can no longer
  land in another session whose name starts with the stopped one's.
- **A stop no longer loses questions to you without a word.** Stop and `lado stop` say how
  many open questions close, a closed card reads "Closed: the session stopped", and after a
  resume the supervisor gets the unanswered ones to ask again.
- **Closing a window puts you back where you were.** After Esc or Cancel in Take control, Resume
  and every other window, the keyboard is on the button that opened it, and Tab goes on from there.
- **A tooltip no longer pops up when you come back to LADO's tab.** A session's card and
  other tooltips stay hidden on your return; Tab or the pointer shows them as usual.
- **Placeholders read well in the dark theme.** Every field's hint now has the muted text
  colour instead of the browser's pale grey.
- **`lado project set` no longer prints a secret in its error.** A value typed with a
  leading `-` before `--`, or as `--secret=…`, was repeated by the refusal; the refusal
  now names none of the command line's words and says how to give the value.
- **Settings stays on screen on a tablet held sideways.** The left rail ends with the visible
  part of the screen, so Report a bug and Settings can be reached.
- **The Resume window shows the whole folder.** Where wraps a long path onto several lines, so
  on a phone you can read it to its end.

### Docker image

- **Codex agents run shell commands in LADO's container.** Codex's sandbox cannot start in
  Docker, so in the mode `default` every command asked "retry without sandbox?". They now
  run without it there, and the session's start says so.

### Upgrade

- **Running sessions restart with the update.** `lado update` stops and resumes them; after
  an update made another way, restart them yourself.
- **Going back to an older version forgets your model servers.** `lado update` to a version
  before 0.45.0 says so and lists the folders of keys left on disk.
  [docs/install.md](docs/install.md#going-back-to-an-older-version)

### For integrators

- MCP: `list_models` lists every agent CLI's models, `spawn_worker` takes `model`, and
  `list_agents` names each agent's model and effort with where they came from.
- MCP: every LADO tool's result, or its error, carries the messages that came while the agent
  works, as text and in `lado_messages`.
- API: model servers, models and default models (`/api/model-settings`, `/api/model-servers`,
  `/api/models`, `/api/model-defaults/{cli}`); `POST /api/sessions` takes `model`.

## 0.44.0 (2026-11-02)

### New

- **Agent CLI logins in Settings.** Providers and environment shows how each CLI is logged
  in and from where, with one button to log in; Claude Code takes a pasted subscription
  token or API key, from a phone too.
- **Codex agents share your Codex login.** Log in once, in a terminal or in Settings: by a
  sign-in code, a ChatGPT Business or Enterprise access token or an API key, from a phone
  too; in Docker, `OPENAI_API_KEY` in `secrets/` works as well.

### Improved

- **Sessions start without "Yes, I trust this folder".** Claude Code trusts the session's
  repository at once, so a session started from the UI or a phone does not wait; the
  repository's own Claude Code settings apply.
- **Nothing starts without the login its CLI needs.** New session and Resume grey out a CLI
  that is not logged in, with "Log in first", and `lado start` refuses; a resumed agent
  waits for the login and then starts.
- **Providers and environment opens at once.** It shows the last check while a new one
  runs (↻ turns), and only what you can fix: a CLI missing, an untested version, a sign-in
  it cannot check, an unreadable login shell.

### Fixed

- **Claude agents no longer stop at a screen nobody sees.** Bypass mode's warning and "New
  MCP server found" are answered at start; an agent still silent 30 s after its start
  shows in Needs you as waiting for an answer in its terminal.
- **No "Warnings:" box over a new session** for LADO's own setup of Claude Code; those notes
  are in the session's log.
- **A saved login no longer shows "waits for this login"** next to "Logged in".
- **Codex agents no longer ask to trust the repository** nor to review its Codex hooks, in
  every permission mode; a repository your Codex marks untrusted stays so.
- **Codex agents start faster.** They no longer download the plugins catalogue at every
  start.
- **A Codex supervisor no longer hangs on "Waiting for agents".** With newer OpenAI models
  it no longer waits for Codex's own subagents, and your messages reach it.
- **A project's page scrolls on a phone.** Its variables, secrets and Delete project are no
  longer cut off below the screen; the project list scrolls too.

### Docker image

- **LADO in Docker with one command, Windows too.** `curl -fsSL …/install.sh | sh` (on
  Windows `irm …/install.ps1 | iex`) asks for your workspace, starts LADO and opens it; run
  it again to update. [docs/install.md](docs/install.md#install-with-one-command).

## 0.43.0 (2026-10-26)

### Added

- **Projects in the terminal.** `lado project create|list|show|rename|delete` keeps a
  project as a folder in your workspace's `projects/`; `lado doctor` checks them.
- **Sessions in projects.** `lado start --project <id> --repo <name>` starts in a
  project's repository, and its sessions stay in the project; a folder in `projects/`
  offers that command instead of an ordinary session.
- **A project's repositories.** `lado project repo add` clones a git URL or makes one from
  scratch in the project's folder; `lado project repo remove` shows the unpushed work first.
- **A project's variables.** `lado project set <id> NAME VALUE` gives every agent of the
  project's sessions a variable of its own, over `LADO_ENV_DIR`'s; `lado project unset`
  removes it.
- **A project's secrets.** `lado project set <id> NAME --secret` asks for a key without
  echo (or reads it from a pipe) and gives it to the project's agents only; it is kept in
  `~/.lado/projects/<id>/secrets/` and never shown again.
- **Projects in the web UI.** The Projects section lists your projects, makes a new one,
  and sets, replaces and removes a project's variables and secrets; a session's head links
  to its project.
- **New session in a project from the browser.** New session's fourth way, Project, picks a
  project and one of its repositories and starts there as `lado start --project` does; a
  project's folder typed in Folder and the project's page lead to it.
- **A project's page in the web UI.** It lists the project's repositories and sessions,
  adds a repository by a clone or from scratch, deletes one after showing the work not on
  its remote, starts a session in one, and renames the project in place.
- **Delete a project from its page.** Delete project shows what goes (the work not on a
  remote, the sessions, the variables and secrets by name) and deletes it once you type its
  id, as `lado project delete` does.

### Changed

- **The workspace is `~/workspace` without `LADO_REPOS`.** New clones and fresh starts go
  there (was `~/lado`); sessions in `~/lado` keep working.
- **Compose takes the workspace from `LADO_WORKSPACE`.** An installed `.env` with
  `LADO_PROJECTS` keeps working; renaming it to `LADO_WORKSPACE` is optional. A missing
  workspace folder is no longer made on the host: `docker compose up -d` refuses.

### Improved

- **The folder LADO keeps your code in is called the workspace.** `lado doctor`, the New
  session window, compose's message and the guide use that one name; nothing to change in
  your installation (`LADO_REPOS` stays).
- **Warnings and refusals in the New session window stand out.** They show as amber and
  red panels; hints stay quiet.
- **Removing a project or a repository names more of what it loses.** Commits on a
  detached HEAD and stashes are listed too, and a repository's sessions from before
  projects are named and forgotten with it.
- **`lado update` back to an older version puts the database back itself.** Going from
  0.43.0 to 0.42.0, it warns what is lost before it asks, refuses without the upgrade's
  backup, and restores it; projects' folders and secrets stay on disk.

### Fixed

- **An agent stopped by a temporary API error is resumed again on an older LADO home.**
  On a `~/.lado` made before LADO 0.7.0 the planned resume never came, and the session
  loop stalled for every agent of the session; now the agent goes on as planned.
- **Private repositories in Docker use the token of `/run/secrets`.** Adding a kit or a
  marketplace and cloning by URL from the web UI now take `GH_TOKEN` from the secrets
  folder, as the agents do; a clone into a project takes the project's own secret.
- **`lado update` no longer deletes the database's backup.** The copy LADO made before
  upgrading the database stays in `~/.lado/backups/`, so you can go back with it.
- **The commands `lado update` shows to run by hand go back to an older version too.**
  They put the database's backup back, skip the sessions it lacks, and name the installer
  you have instead of a `pip` that is not there.
- **`lado doctor` after an upgrade tells the truth about the database.** It no longer says
  LADO was upgraded under a running session: a `lado.db` line says `lado ls` or `lado start`
  upgrades it, or names the sessions to stop first. An incompatible database now fails it.
- **The chat's times stand on one line.** Messages, run lines and closed gates end their
  times on the same edge; Copy message sits right before a message's time, and a touch
  screen, where you copy by selecting, no longer shows it.
- **On a phone a gate's comment or your own answer has room above the keyboard.** Tapping
  the field opens the waiting card over the chat instead of squeezing it to a strip.
- **The chat shows a flow gate once.** The gate's own row stands under the move that led to
  it; the extra "waits for you" line above it, which stayed after you answered, is gone.
- **`lado uninstall` leaves no `~/.lado` behind.** It waits for the agents to end, so an
  agent that ends a moment later no longer makes the folder again; one that does not end
  stops the uninstall with the `kill` command for it.
- **A worker that is slow to start is no longer shown stopped.** On a busy machine a
  worker could be marked stopped before its window opened, with its task dropped; LADO now
  waits for the window.
- **Resume session waits for a provider that can run.** While the window says the
  session's provider cannot run, Resume session is off, as Start is in a new session.
- **Where suggests your workspace's folders after an early click.** Clicking into Where
  right after the New session window opens shows them as soon as LADO knows the
  workspace, with no second click.
- **No more "database is locked" from the session loop on a busy disk.** LADO's database
  no longer waits for the disk on each write, and a lock that clears within a minute is
  no longer counted as an error.

### Docker image

- **uvx works in the image.** MCP servers and tools started with `uvx` run in the
  container, at the image's uv version.

## 0.42.0 (2026-10-20)

### Fixed

- **Phone: nothing hides the composer.** The browser's bottom bar no longer covers the
  chat's input, the waiting card or its Send button; with the keyboard open the page
  shrinks above it.
- **The session's header shows its real state.** It matches the session list: orange
  when the session needs you, pulsing green while agents work, a ring when they idle.
  Tap or hover the dot to read it in words.
- **Attached files show their preview.** Files attached right after a chat opens no
  longer show a crossed-out eye, and images keep their thumbnails.

### Docker image

- **Everyday tools for agents.** `jq`, `rg`, `unzip`, `zip`, `xz`, `bzip2`, `patch`,
  `file`, `rsync`, `sqlite3`, `tree`, `lsof` and `nc` are in the image, so agents and kit
  scripts find them in a fresh container.
- **openspec is built in.** The sdlc kit starts in a fresh container without installing
  anything (openspec 1.14.1).
- **`python3` works.** `python3` and `python` run Python 3.13 unless your project names
  another version; install a project's packages in a virtual environment.
- **UI tests run in the container.** The image has the system libraries Chromium needs,
  so `make test-ui` works after `make browser`.

## 0.41.0 (2026-10-18)

- The web UI forgets stopped sessions in one go: a bin on the session list's Stopped band
  opens a window with the stopped sessions the list shows, all ticked; clear the ones to
  keep and press `Forget N sessions`. Sessions with open runs stay unless "Also forget
  their open runs" is on; each session is forgotten as the single Forget does, and a
  refused one is shown with its reason. Stop's popover has `Stop and forget` for a
  session without open runs.
- Start from scratch: a session no longer needs a repository made by hand or a GitHub
  account. The New session window's switch reads **From scratch | Folder | Clone from
  URL** and opens in From scratch while LADO has no sessions (else in Folder, as before):
  type a name in any words (`Сайт кофейни` gives the folder and session `sait-kofeini` and
  the title `Сайт кофейни`), **Create in** shows the folder (`$LADO_REPOS/<name>`, else
  `~/lado/<name>`), and **Create and start** makes it a git repository with one empty
  commit, `Start from scratch`, and starts the session. Only a new or empty folder outside
  any repository is taken, and none of your files goes into a commit; in Folder an empty
  folder offers **Start from scratch here**. When git does not know whom to sign commits
  with (`user.name`, `user.email`; in the container `LADO_GIT_NAME` and `LADO_GIT_EMAIL`
  in `.env`), the window says how to set them. From the terminal: `lado start --new
  <folder>`. `lado doctor` has a new check, `git author`.
- The UI opens LADO on a phone or another computer: the system panel's new QR-code icon
  shows a QR code and the link with its token (Copy link), or says what makes one; New
  link… logs everyone else out without a restart. In Docker set `LADO_LISTEN=0.0.0.0` and
  `LADO_PUBLIC_HOST=<this computer's name>` in `.env`. `lado ui`'s `From another machine`
  line now comes from the server and names this machine's address in its network instead
  of its hostname; in a container with `--no-open` it goes to stderr. The panel's
  `GitHub ↗` is now the GitHub icon.
- LADO's image carries mise, `make`, `gcc` and `g++`: an agent in the container installs
  the toolchain a project needs (Go, Rust, Java, a Python, ...) by itself, by the
  project's version files (`.tool-versions`, `mise.toml`, `.go-version`, ...), into the
  home volume, where it stays after a recreation and an update. The agents are told so in
  their instructions, only in a container; the image's Node 22 stays the agents' Node.
  Other system packages and databases are not covered (docs/install.md, The projects'
  toolchains).
- In LADO's container an agent's `npm install -g` works: it failed with `EACCES` at any
  uid. It and `uv tool install` now write to `~/.local` on the home volume, whose `bin`
  is on every agent's `PATH`, and also `docker compose exec`'s installs go there instead
  of the image's `/opt`.
- The UI server no longer lets anyone in when `LADO_HOME/server-token` is empty (left by a
  failed write, e.g. a full disk): an empty file gets a new token, the token is written
  atomically, and an empty token is always refused.
- The human can answer a gate or an agent's question with files: the comment for the next
  step and the fields of Other… and Skip take files as the composer does (the paperclip,
  paste, a drop on the field), and a reply of files only is an answer. The agent gets them
  with the answer (a gate's next step in its note's `Artifacts:` line; at a loop limit,
  Cancel run gives them to the supervisor), and the chat shows them under the answer: in
  the closed question's card and under the run's move, previews and chips.
- The web UI on a phone: on a touch screen no wider than 600 px or no higher than 500 px
  it picks a phone layout by itself. The rail opens from a Menu button (☰, with the Needs
  you count); the top bar is one line, and on a session's page its title opens a sheet with
  the whole folder, git, the kits with their versions, the CLI, Rename, Copy path, Copy
  link and All sessions. Sessions is the list; a session's four tabs fit the screen; the
  feed scrolls by itself while the waiting card and the composer stay at the bottom; a
  flow event's text wraps whole; held sideways, the waiting card starts minimized and a
  tab opens it; a terminal shows over the whole screen with Close terminal; a tap on a
  hint (a kit, the CLI) shows its tooltip. A computer, with a mouse, keeps its layout at
  any window size.
- Install with Docker: docs/install.md's "Your first session" says how to answer Claude
  Code's question whether to trust a repository it has not seen ("Yes, I trust this
  folder"; Enter alone answers "No, exit" and closes the agent), and README's Docker start
  first checks the shell for `LADO_*` and `COMPOSE_*` variables, which beat `.env`.
- Upgrade: schema 31, restart running sessions after the update (lado update does it).
- Upgrade: Docker: take 0.41.0's `compose.yaml`, as every update does (docs/install.md,
  Update the container). Only it publishes the port on `LADO_LISTEN` and passes
  `LADO_LISTEN` and `LADO_PUBLIC_HOST` to the container: under 0.40.0's no other device
  reaches LADO and the UI shows no link for a phone.
- API: `GET /api/scratch-target` (`ScratchTarget`), `where` of kind `scratch` and `title`
  for `POST /api/sessions`, `FolderInfo.scratch`.
- API: `GET /api/access` (`AccessInfo`), `POST /api/access/new-token`.
- API: `POST /api/sessions/{name}/answers` and
  `POST /api/sessions/{name}/gates/{gate}/answer` take `artifacts`; `GateInfo` gains
  `answer_attachments`.

## 0.40.0 (2026-10-17)

- Install with Docker: docs/install.md has a Docker section, from nothing to an agent that
  pushes over ssh, with compose first (`compose.yaml` of the latest release, `.env`,
  `docker compose up -d`), the logins, update, going back, a second LADO, removal of only
  its own container and volume, and what to do when something goes wrong. README and
  docs/install.md now present two ways to install, Docker first and recommended, then
  PyPI, and say how to update each. Every GitHub release now carries its `compose.yaml`,
  and each update downloads its version's (`releases/download/v<version>/compose.yaml`)
  before `docker compose up -d`. Coming from 0.39.0 needs the new `compose.yaml`: under
  0.39.0's the container has no git identity (`LADO_GIT_NAME`, `LADO_GIT_EMAIL`), no ssh
  agent (`LADO_SSH_AGENT`) and no `secrets/`.
- LADO's image knows GitHub's ssh host keys: an agent's first `git push` over ssh from a
  new home volume no longer fails with `Host key verification failed`.
- In LADO's container the web UI's Clone from URL works with an ssh address
  (`git@github.com:...`): the UI server now uses the host's ssh agent (`LADO_SSH_AGENT`)
  as the agents do. Before, the branch list failed with `github.com refused this machine's
  ssh key` while `ssh -T git@github.com` worked.
- In LADO's container, a session folder outside the projects folder (`LADO_REPOS`), which
  your computer does not see, gets a warning in the New session window (under Where and
  Clone into) and at `lado start`; the session still starts. Outside a container nothing
  changes.
- The comment of a gate's answer shows once in the chat, under the run's move it made,
  no longer also under the closed gate. A closed gate is a folded card that says it opens
  (its flag, run and state, the answer's chip coloured by where the run went, by whom, a
  chevron); opened, it shows the question and the answer on your ground, and folds the
  note (6 lines, then Show more) and the supervisor's recommendation ("you agreed" or
  "you answered otherwise") into a line each. Your own moves in a run's group stand on
  your ground, as your messages do. lado.db goes to schema 30.
- Renaming a session in the UI takes its name on Tab: while the title field is empty, or
  holds a start of the name, the rest of the name shows grey, and Tab (or → at the end)
  makes the name the field's text with the caret at its end, to type on and save with
  Enter. The hint under the field says so; with any other text Tab leaves the field and
  saves it, as before.
- LADO's container takes its sessions with it: `docker compose down` or `stop`, `docker
  stop`, or Docker's own end stops every running session as `lado stop` would (`docker
  logs`: `lado: the container stops: stopped sessions "app"; they resume at its start`),
  and the container's next start, after a new image's migration too, resumes them, as it
  does the sessions of a container that was killed (`lado: resumed session "app" at the
  container's start`). Sessions stopped by hand stay stopped; a session that cannot be
  resumed stays stopped with the reason in `docker logs` and is not tried again. Each
  resumed supervisor takes one model turn at the start and starts the workers its open
  flow runs need. Outside a container nothing changes.
- Agents get variables from a folder of files: with `LADO_ENV_DIR` set to an absolute
  path, each file directly in it is a variable (its name the file's, its value the
  content), laid over the login shell's environment at every agent's start, so a new file
  reaches the next agent and a kit's MCP server that needs it starts. A file LADO cannot
  use (a reserved name such as `PATH` or `LADO_*`, not a variable name, over 64 KiB, not
  text) is named in `lado start`'s warnings and by `lado doctor` (`Variables from
  outside`, names only), never applied. Without `LADO_ENV_DIR`, or with no folder or the
  null device at its path, nothing changes and nothing is said.
- LADO's container gives the agents real access: variables from an optional `secrets/`
  next to compose.yaml, mounted read-only at `/run/secrets` (`GH_TOKEN`,
  `CLAUDE_CODE_OAUTH_TOKEN`, a kit's key), never in `docker inspect`; git's identity from
  `LADO_GIT_NAME` and `LADO_GIT_EMAIL` in `.env`; git over https to github.com through
  gh (`GH_TOKEN` or `gh auth login` inside); and the host's ssh agent through
  `LADO_SSH_AGENT` without root's group. compose starts without `secrets/`, and LADO says
  nothing about it (`lado doctor` says how to give secrets); `LADO_SECRETS=./secrets` in
  `.env` and `mkdir -m 700 secrets` enable it, and compose then refuses to start while the
  folder is missing. The headers say how Claude Code, OpenCode and Kilo log in.
- A tab of the web UI closed or reloaded the very moment its clone shows running now
  cancels the clone at once too; before, the server cancelled it only after 150 s.
- The fields of the web UI's waiting card where the human writes, an own answer, a
  skip's comment and a gate's comment for the next step, open 3 lines high and grow with
  the text up to 8 lines, then scroll inside, like the composer. They have no resize
  handle any more, which grew a field under the Send button and off the screen; while
  the human types, the field's lower edge stays in view.
- The web UI's waiting card no longer cuts the focus ring of a gate's comment field on
  its left side, nor the ring of an own answer or of a question the human came to from
  the feed: the ring shows whole on every side, and nothing in the card moves.
- The UI's Activity tab: the checkbox "Show agent messages" is now a small icon at the end
  of the team's row, "Messages between agents", whose tooltip says whether the messages
  agents write to each other are shown and what a click does; the agents' chips no longer
  wrap for it in a narrow column.
- One-line texts may hold no hidden characters: a session's title, an agent's message
  summary, question and choices, `note_summary` and artifact title or summary are refused
  when they hold a line or paragraph separator, a bidi control (U+202A–U+202E,
  U+2066–U+2069) or a zero-width character (U+200B, U+FEFF), as they were for control
  characters, and the error names it (`a title is one line of visible text: U+202E
  RIGHT-TO-LEFT OVERRIDE is not allowed`); an emoji joined by U+200D stays. The human's
  chat message, gate comment, `lado flow-set` reason and uploaded file name are cleaned of
  them for their one-line form, and the whole text stays in the body (a `lado flow-set`
  note now keeps the whole reason too).
- Upgrade: schema 30, restart running sessions after the update (lado update does it).
- API: each closed gate in the UI server's gates keeps the run's event that closed it
  (`closed_by_event`).

## 0.39.0 (2026-10-15)

- Every release publishes LADO's Docker image, `docker pull ghcr.io/ladohq/lado:<version>`
  (linux/amd64 and linux/arm64; `latest` is the newest final release, a release candidate
  only its own tag), tested on each architecture before anything is published. It carries
  all four agent CLIs at the versions LADO is tested with: Claude Code, Codex CLI (only
  installed: its login does not reach the agents yet), OpenCode and Kilo CLI. The GitHub
  release names the image.
- `docker/compose.yaml` runs `ghcr.io/ladohq/lado:${LADO_VERSION}`: set `LADO_VERSION` (in
  `.env` next to the file), update by changing it and `docker compose up -d`, go back by
  putting the version before back. The image before an update keeps its version's tag, so
  nothing is kept by hand, and a second LADO, a folder of its own with its own `.env`,
  updates without touching the first.
- Before LADO upgrades `lado.db` to a newer schema, by any command and wherever it runs (a
  new Docker image on an old home volume, a LADO upgraded by hand), it copies it to
  `LADO_HOME/backups/lado.db.schema-<N>` and says so on stderr (in a container: `docker
  logs`). When the copy cannot be written, nothing is upgraded. A migration that fails is
  one message, without a traceback: `lado.db` is unchanged, where its backup is, and how
  to go back (in a container: the image of the version you ran before on the same home
  volume). `docker/compose.yaml`'s header gives the steps back after a migration that
  succeeded.
- A session can have a title, shown in the UI over its name (the list, the head, the
  browser tab, Needs you and notifications), the name small beside it: set it with the
  pencil in the session's head, Rename… in the session list's ⋯, or `lado title <session>
  TEXT` (`--clear` removes it); `lado ls` shows it. The name stays the session's
  identifier: its address, branches and CLI name do not change. The list's search finds a
  session by either. lado.db goes to schema 28.
- After an update from the UI, the System panel no longer says an update is running and
  keeps its Update… button: the page's wait ends once the update has released its lock.
- In a container (`LADO_CONTAINER`, which LADO's Docker image sets), `lado update` and the
  UI's update refuse at once, stopping nothing: a new image updates LADO there. When a
  newer LADO is out, `lado ls`, `lado doctor` and the System panel name its image
  (`ghcr.io/ladohq/lado:<version>`) and no command. `lado doctor`, the System panel (a
  `container` mark beside the version) and the system info for an issue say that LADO
  runs in a container.
- In a container the UI server no longer warns that it is open to other machines: it notes
  that how the container publishes its port decides who reaches it. `lado ui` there prints
  only the link for the host's browser and opens none, and the system info for an issue
  says the server runs in a container. `LADO_REPOS` names the folder of your repositories:
  the New session window suggests its subfolders in an empty Where, a clone by URL goes
  there by default (`lado start <git-url>` too), and `lado doctor` shows it.
- The UI colours a flow step's outcome by the order its flow declares, in the chat as in
  the Flows tab: green forward, orange back, so a `ready` after a review's `changes` no
  longer turns orange. A step back has a return icon, and hovering an outcome says where
  the step goes and, for a step back, which states run again.
- LADO's Docker image is in the repository (`docker/`): LADO from the build's wheel and
  the agent CLIs, started with one `docker run` (or `docker/compose.yaml`, whose `LADO_PORT`
  sets the port inside and on the host alike). `make docker` builds it from a checkout; CI
  builds and tests it on amd64 and arm64. Your projects folder is
  mounted at its own path (`-v "$P:$P" -e LADO_REPOS="$P"`; compose does it for
  `LADO_PROJECTS`), so a worker's worktree made in the container works on the host too,
  and on Linux the container's user takes the folder owner's uid, so the files the agents
  write are yours. `docker logs` warns when that folder is not mounted or not writable.
- `lado doctor` warns when LADO may not write in its repositories folder (`LADO_REPOS`).
- Selecting text in the UI shows a small bar to copy it or quote it into the composer; a
  quote from an artifact names it and its lines. Code blocks and messages have a copy
  button that shows on hover.
- UI: in a session's chat the waiting card can be minimized to one line, so the chat has
  the room while you talk a gate over with the supervisor; it comes back by itself when
  something new waits. Its top edge can be dragged to give it another height. Both are
  remembered in the browser.
- Upgrade: schema 28, restart running sessions after the update (lado update does it).
- API: `PUT /api/sessions/{name}/title` (`TitleChange`), `SessionInfo.title`,
  `Limits.max_title`.
- API: `GET /api/repos-folder` (`ReposFolder`).
- API: `UpdateInfo.container`; in a container `POST /api/update` is refused with 409 and
  `UpdateInfo.by_hand` is empty.

## 0.38.0 (2026-10-14)

- `lado stats` prints how you used LADO on this machine in the last 30 days (`--days N`,
  `--all`): sessions, agents per agent CLI and per role (with its kit), turn errors, flow
  runs, gates and how often you answered as the lead advised, questions, undelivered
  messages and LADO's own errors. It sends nothing.
- LADO now keeps an anonymous local record of these counts (no names, paths or texts),
  filled from your existing history at the upgrade, so `lado forget` no longer makes them
  smaller; the statistics report counts from it with the same fields. `lado log` names an
  agent's kit in its `spawned` line.
- `lado bug-report` and **Report a bug** on the UI's left menu: a report for a new GitHub
  issue, with the system info and LADO's errors of the last 30 days by kind, and no paths,
  session or repository names, nor message texts; a link opens GitHub's new issue form
  filled in with it (the terminal asks first), and nothing is sent until you submit it.
  `errors.jsonl` now keeps each error's scrubbed form too.
- UI: the expanded waiting card covers the session's chat (on Needs you, the page) instead
  of the whole window, so an artifact opened from it shows over it; Esc closes that
  artifact first, then folds the card. On Needs you an artifact opens over the page,
  keeping the answers you picked.
- Each release now also appears on GitHub (github.com/ladohq/lado/releases) with this
  changelog's section as its notes and the wheel and sdist attached; a release candidate is
  a GitHub pre-release.
- UI: the empty strip above a session's tabs is gone: the tabs start right under the top
  bar, level with the terminals' tabs; a start or resume notice still stands above them.
- `lado server stop`, `lado update` and `lado uninstall` wait until the old UI server's
  process has ended; a server that has stopped no longer makes `~/.lado` again after
  `lado uninstall`.
- Messages queued during an agent's turn reach it in its turn-end hook's output whenever
  its CLI takes that output; a race sometimes pasted them into its window.
- A gate in a session's chat always shows after the run's move that opened it.
- Upgrade: schema 27, restart running sessions after the update (lado update does it).
- API: `GET /api/bug-report`.

## 0.37.0 (2026-10-13)

- `lado uninstall [--dry-run] [--keep-data] [--yes]` removes LADO: it stops the UI server
  and every session, removes the worktrees and branches `lado finish` would remove (merged
  and clean) and lists the others with their git commands, deletes `~/.lado`, then the
  program installed with uv tool or pipx. With another `LADO_HOME` it deletes only that
  folder and keeps the program. `--keep-data` keeps the data and the repositories, so a
  LADO installed again resumes the sessions. See docs/install.md, Uninstall.
- `lado start --prompt TEXT` / `--prompt-file FILE` (`-` reads stdin) and the New session
  window's First message row give the supervisor a first message from you, also on a
  resume, where it comes after LADO's `session resumed`. The supervisor answers in the
  chat; the text never goes on an agent's command line.
- API: `prompt` in `POST /api/sessions` and `POST /api/sessions/{name}/resume`.
- The chat: a closed question card shows the choice you picked once, marked in its list;
  the reply block under it keeps who answered, when, and your comment.
- The supervisor's recommendation on a flow gate or on another agent's question is part
  of its card (the recommended option is the blue button; a disagreement is marked in
  orange) and of `lado answer` and the popup, instead of a separate chat message. LADO
  asks the supervisor for it each time; you can answer before it comes.
- MCP: the supervisor's tool `recommend`; the gate's line to the supervisor is now the
  request `recommend on gate #<id>: …`. API: `recommendation` in `GateInfo` and a
  question's `MessageInfo`. Schema 26: restart running sessions after the upgrade.
- The chat and Needs you: one card above the composer holds what waits for you in a
  session, a tab per agent with open questions and per open gate, each in that agent's or
  run's colour. An agent's tab takes a choice, your own answer (Other…) or Skip for each of
  its questions and sends them together: the agent gets all the answers at once and
  starts one turn. A gate's tab answers the gate as its card did. The card expands over
  the window (Esc folds it). In the feed an open question or gate is one line whose arrow
  leads to its tab; the hint over the composer is gone; a dismissed question reads
  "skipped". Each question shows the supervisor's recommendation, and its recommended
  choice comes picked: Send sends it unless you pick otherwise.
- API: `POST /api/sessions/{name}/answers` takes the answers to one agent's questions
  together; `POST …/questions/{id}/answer` and `…/dismiss` are gone.
- LADO asks you once, in the UI's banner and in `lado start` / `lado ui` on a terminal,
  whether it may send anonymous usage statistics and its own errors to its maintainers;
  nothing is sent before a yes. Settings → Usage statistics, `lado telemetry
  status|on|off|show`, `DO_NOT_TRACK=1` or `LADO_TELEMETRY=0` (docs/telemetry.md). An
  unreachable endpoint changes nothing you see.
- Every unexpected error of LADO (a command, a hook, an MCP tool, the session loop, the
  UI server) goes to `LADO_HOME/errors.jsonl` with its version and traceback, whatever you
  choose. `errors.jsonl`, `hooks.log`, `loop.log` and `server.log` stay under 1 MiB plus
  one `.1` file each.
- API: `GET`/`POST /api/telemetry`, `GET /api/telemetry/preview`, `SystemInfo.telemetry`;
  the System panel's row Statistics and the report's `- Statistics:` line.
- Release candidates: a minor release is first published to PyPI as a pre-release
  `X.Y.0rcN` for testing (docs/release.md). A final release of LADO is never offered one;
  a LADO on a release candidate is offered the next one and the release, and says it is a
  pre-release (`lado doctor`, the System panel's `pre-release` pill). API:
  `prerelease` and `available_prerelease` in `UpdateInfo`.
- The artifact panel shows all its buttons in one row at its top: Open in Artifacts tab,
  Open in new tab, Download and Copy link, then Expand and ×; a panel narrower than
  560 px shows the actions as icons with a tooltip.

## 0.36.0 (2026-10-12)

- `lado start <git-url> [<folder>] [--branch NAME]` and the New session window's Clone
  from URL clone a repository (by default into `~/lado/<repo>`; the window lists its
  branches by itself) and start a session in it, with git's progress and a cancel. LADO
  uses only the access git has on the machine, never asks for a password, and never
  touches a folder that exists: a clone of the same repository there is offered as it is.
- API: `POST /api/remote-branches`, `GET /api/clone-target`, `POST /api/clones`,
  `GET /api/clones/{id}`, `DELETE /api/clones/{id}`, `POST /api/clones/{id}/cancel`.
- Install guide for macOS, Linux and Windows (WSL2): README's Install section and
  docs/install.md.
- README's Update section is rewritten for users and says how to update from the web UI;
  the details (the steps, the rollback, updating by hand) moved to docs/install.md.
- Kits guide, docs/kits.md: find and install a kit, use kits in a session, create one (the
  flow format included), release new versions and share it. README's Kits section is a
  short overview that links it.
- Marketplaces guide, docs/marketplaces.md: what a marketplace is, how to make your
  team's own, its `index.json` and the CI that builds it, and how to propose a kit to the
  official marketplace. README has a Marketplaces section that links it.
- `lado start` and the UI's New session window say what a folder lacks: a file, git not
  installed, git that does not run (the macOS stub without the Xcode tools), not a
  repository, git refusing to read it, no commits; with the command that fixes it, which
  the window copies. No traceback or server error without git, also in `lado kits add`.
- `lado doctor` checks git (missing, not running, older than 2.31), and the System panel
  and its report show git's version.
- API: `FolderInfo.has_commits` is replaced by `problem_kind` and `hint`; `SystemInfo`
  has `git`.
- Kits come only from the installed and the built-in ones: a repository's `.lado/kits` is
  no longer read, so a session started with such a kit fails on resume with `kit not
  found`. To keep using a kit folder, install it once: `lado kits add <folder>` (read in
  place, so your edits show in the next agent). `lado kits --repo` is gone, and
  `GET /api/kits` takes no `where`: the list is the same for every folder.

## 0.35.0 (2026-10-11)

- Codex CLI runs read-only agents: their worktree tool is off, and on a model Codex has no
  metadata for, such as a local one, no tool but the shell writes files; each launch warns
  that an OpenAI model may keep apply_patch.
- LADO's messages to a read-only supervisor no longer tell it to start, merge or finish
  workers: they say what waits and your way (`lado flow-set`, `git merge`, `lado finish`).
- Codex CLI agents no longer get Codex's goal tools (`features.goals = false`): local
  models looped on them.
- UI: an artifact opened in a new tab scrolls when it is longer than the window (it was cut
  off on a wide window); a text record's bar stays on top.

## 0.34.0 (2026-10-11)

- Read-only roles: `read_only: true` in a role's frontmatter takes its agent's file
  editing tools away (Claude Code, OpenCode, Kilo; Codex CLI refuses such an agent), hides
  LADO's command tools from a read-only supervisor, and tells the supervisor (or you) when
  the repository changed during one of the agent's turns.
- The database schema is now 25: restart running sessions after the upgrade (`lado update`
  does it).
- UI: the artifact panel's width is yours: drag its left edge (a grip in its middle), or
  Expand it to almost the whole window; the browser remembers it.
- UI: in Activity's Team, a flow run's frame no longer spells out the run's name: its
  dashes are in the run's own colour (one of four, kept for the run's whole life), and a
  small Flows icon links to the run, its tooltip naming it.
- A Claude Code or Codex agent told at its turn's end to `read_messages` now gets the
  message's body in the turn that follows, where it used to get nothing until a later
  turn ended. A message an agent has read is never typed into its window again.
- A message handed to a Claude Code or Codex agent at its turn's end no longer arrives a
  second time when the turn that follows runs long without a tool call (a slow model): LADO
  waits for that turn to end, up to 10 minutes, instead of typing it in again after 15 s.
  Their turn-end hooks now have a 60 s limit.
- UI: an agent's terminal you control is marked in blue (its bar says "You're typing into
  <agent>", a frame around it, a keyboard on its tab) and goes back to view by itself when
  the page is hidden, the panel folded, the connection lost or after 10 minutes without
  input. The bar no longer says "live": it names the connection only when it is not open.
- The team chips above a session's Activity all look the same, compact and without the
  role (it is in the tooltip); the supervisor's chip no longer looks unlike the others.
- Markdown tables wrap their cells to fit the column; they scroll sideways only when their
  columns cannot fit.
- Dismissing an agent's question in the UI no longer loses what you typed: the button
  reads "Dismiss with comment" and the agent gets your text with the dismissal. The
  question and gate cards' buttons are now one height; "Submit" is called "Send".
- A flow run whose branch was pushed ends cleanly once merged: its worktree, branch and
  workers go, where the end used to fail and leave the workers behind. A worker whose
  branch or worktree was deleted by hand can be finished again (`lado finish`, the UI,
  `finish_worker`): it removes what is left and says what was already gone.
- UI: the session list's line under a Running session's name says its agents and how long
  the session ran, as its head does (`2 agents · 1 d 8 h`), instead of the time since its
  agents' last status change; a Stopped one says when it stopped and how long it ran. The
  card says the run time too. The API's `SessionInfo` no longer has `activity_since`.
- The supervisor can start a new, independent session in the same repository, with its
  session's kits, provider and settings, for a problem it found or a new ticket: it asks
  you with the brief attached and the choice `Start session <name>`, and once you pick it,
  the MCP tool `start_session` starts the session, whose supervisor gets a copy of the
  brief as its task. Nothing starts without your answer.
- In an agent's terminal in view, the wheel up shows that scrolling needs Take control
  instead of a read-only History layer, which full-screen CLIs never filled. The API's
  `GET /api/sessions/{name}/agents/{agent}/history` is gone.
- On Linux and WSL2, agents' PATH starts as a new terminal's: from `/etc/environment`
  (else the Linux login default), so a CLI in `/usr/local/bin` is found; on WSL with
  `/usr/lib/wsl/lib` but not the Windows PATH (add a Windows folder in `~/.profile` to give
  it to agents). `lado doctor` says where the agents' PATH starts from.
- On native Windows, `lado` says in one line that it runs only inside WSL2 instead of
  failing with a traceback (`No module named 'termios'`).
- Open in new tab for Markdown, text and images too: the artifact opens alone, without
  the UI around it.

## 0.33.0 (2026-10-10)

- On macOS, agents started over ssh (also by `lado update`) run in the graphical session,
  so Claude Code reads its login from the Keychain; LADO warns when it cannot. `lado doctor`
  and the UI's system panel say where LADO and its tmux server run (Graphical session), and
  the update's plan says where the agents resume.

## 0.32.0 (2026-10-09)

- The UI's `live` opens a system panel: LADO's version, the server, how long it runs, its
  home, tmux, the providers and the update check (with a check now), and one click to copy
  the system info for an issue (no paths, addresses, session names or tokens). A newer LADO
  shows as `↑ X.Y.Z` beside `live`, in place of the line under the top bar, and the panel
  updates LADO: it shows `lado update`'s plan, restarts, and says how the update ended.
- `lado update` backs up lado.db (`~/.lado/backups/`) before installing, and rolls back to
  the old version when the new one does not install right or its UI server does not come
  up, restoring lado.db only when its schema changed. It writes `~/.lado/update.log` and
  `~/.lado/update-result.json`, and refuses a second update while one runs. A session that
  does not resume no longer leaves the "an update did not finish" mark once you resume it.

- Codex CLI as a provider: `lado start --provider codex` and `spawn_worker(provider="codex")`.
  Each Codex agent gets its own Codex home in its config folder (its role as
  `developer_instructions`, LADO's hooks, already trusted, its MCP servers); from your own
  Codex config (`CODEX_HOME` or `~/.codex`, only read) it carries your model settings, your
  trust of the folder and of the repository's own hooks. A folder your Codex does not trust
  makes the agent wait for you, as with Claude Code. Your login is not carried yet: it runs
  on a model that needs none (e.g. a local one through Ollama). Permission modes `default`
  and `bypassPermissions`; in Codex's sandbox a worker may commit on its branch. `lado
  doctor` checks it (tested with 0.162).
- A Codex supervisor starts with one short line from `lado`, since Codex starts its session
  only at its first input: one model turn per start.

- A new agent status, `background`: a Claude Code agent whose turn ended while work it
  started still runs (background subagents, background shell commands) shows `background`
  instead of `idle` in `lado ls`, `list_agents`, the API and the UI, and its session counts
  as working. It takes messages at once, as an idle agent does. OpenCode and Kilo report
  no background work, so their agents stay `idle`. In the UI, busy is now a green dot and
  background a half-filled green one, both pulsing (not with reduced motion), and idle a
  grey ring. The Agents page reads a worker's git state again when the agent leaves busy.
  LADO is now tested with Claude Code 2.1.295.

- UI: the Kits page shows its kits as a grid of compact cards instead of a list of rows.
  A newer version a check found shows as `→ vX` with an ↑ button that opens the update to
  that version; an Available kit has a + by its version; Update…, Remove…, Install… and
  Copy address are in each card's ⋯. The session list's ⋯ now also shows on a touch
  screen.

- UI: a session's card (the tooltip of its row and of its icon in the collapsed list) no
  longer has a dot before the name, whose colour differed from the row's own dot; its
  status word now has its group's colour (green Running, orange Needs you, grey Stopped,
  red for a session whose tmux is gone or whose loop does not run).
- UI: the copy buttons (a session's link, path and git URL, an artifact's link, the
  session row's Copy link) copy in one click also on a page served over plain http from
  another machine (`lado ui --host`), instead of showing the text to copy by hand; that
  field shows only when the browser refuses every way to copy.

## 0.31.0 (2026-10-09)

- An agent's role prompt and its first input (a worker's task, a resumed supervisor's
  messages) are no longer on its process's command line, where `ps` shows them to every
  user of the machine: the role is read from a file, and the first input comes as a message
  from `lado` through the agent's queue, for every provider (Kilo and OpenCode see only its
  one-line notice on their command line, never its text).
- UI: the session's head shows its permission mode in the CLI's tooltip, not in the line.
- UI: a session's head is now the top bar, one line (the facts wrap to a second one in a
  narrow window), so the tabs and the chat start about 90 px higher; its status is a dot,
  in words only for a session that needs an action. The server's address moved into the
  tooltip of the feed's link on every page.
- UI: a Running session in the session list says whether its agents work now: a pulsing
  dot and `2 of 3 agents · 4 min` while some agent is busy, a ring and `1 agent · 12 min`
  (how long it has stood still) when all wait for the human's next message; its card and
  its icon in the collapsed list say it too. The API's `SessionInfo` has `busy` and
  `activity_since`.

## 0.30.0 (2026-10-08)

- kit.yaml takes `expects: {commands: [...]}`: the CLIs a kit cannot work without. A
  session start, resume or new worker is refused, with one error naming every missing
  command and its kit, while one is not on the agents' PATH; `lado kits check` lists them
  and warns about one missing on its machine, `lado kits show` says where each is.

## 0.29.0 (2026-10-08)

- kit.yaml takes `expects: {skills: [...]}`: skills another kit of the session must bring.
  `lado kits check` passes such a kit alone; a session in which no kit brings them does not
  start.
- UI: a popover below its button (a copy field, a row's menu) stays inside the window.
- UI: the Artifacts tab shows how many artifacts the session has; a row opens the artifact
  in the panel on the right.

# Installing LADO

There are two ways to install LADO: **Docker**, the recommended one, and **PyPI**.

| | Docker (recommended) | PyPI (`uv tool install lado`) |
|---|---|---|
| What you install | Docker only: the image holds LADO, tmux, git, gh and the four agent CLIs at the versions LADO is tested with | tmux, git, uv and an agent CLI on your computer, then LADO |
| What the agents reach | your workspace folder and the keys you give them (files in `secrets/`, the tokens of Settings → Git servers); no ssh; not the rest of your computer | everything you can: they run as you |
| Agent CLI logins | made once inside the container, or a token in `secrets/`; your own CLI config stays as it is | the logins and config your CLIs already have |
| How you work | the web UI; commands as `docker compose exec lado lado ...` | the terminal (`lado start`, tmux windows with `lado attach`) and the web UI |
| Install | one command, which asks for your workspace folder and what else it cannot find out | `uv tool install lado`, after tmux, git and an agent CLI |
| Update and back | the same command again; by hand a new `LADO_VERSION` in `.env` and `docker compose up -d`, the version before the same way | `lado update` |
| More than one LADO | side by side, each with its own folder, version, logins and keys | one per `LADO_HOME` |
| Systems | macOS (Docker Desktop) and Linux by `install.sh`; Windows by `install.ps1` (Docker Desktop, LADO in Ubuntu inside WSL2) | macOS, Linux, and Windows inside WSL2 |

Take **Docker** unless you want LADO in your own terminal with the agent CLIs you already
use: the agents work apart from the rest of your computer, nothing but Docker is
installed, every CLI is at its tested version, and an install or an update is one
command.

**PyPI** installs LADO on your computer, and what it needs differs by system:

- **macOS**: tmux and uv from [Homebrew](https://brew.sh); git from the Xcode command line
  tools or Homebrew.
- **Linux**: git, tmux and curl from the system's packages (apt on Debian and Ubuntu), uv
  from its installer.
- **Windows**: only inside WSL2, in Ubuntu, exactly as on Linux; native Windows is refused
  with a pointer to WSL2.

On every system LADO from PyPI needs:

- **tmux** (3.3 or newer for the best experience; 3.2 works, see
  [tmux older than 3.3](#lado-doctor-warns-about-tmux-older-than-33)),
- **git** (2.31 or newer, see [git older than 2.31](#lado-doctor-warns-about-git-older-than-231)),
- **[uv](https://docs.astral.sh/uv/)**, which installs LADO and the Python it runs on,
- **one agent CLI**: Claude Code, Codex, Kilo or OpenCode, logged in once.

`lado doctor` checks tmux, git and the agent CLIs and prints the command to install what is
missing. The short version of this guide is in [README.md](../README.md#install).

- [Docker](#docker) (recommended)
- PyPI: [macOS](#macos), [Linux](#linux), [Windows](#windows), [Agent CLIs](#agent-clis),
  [Your first session](#your-first-session), [Uninstall](#uninstall)
- [Update](#update): Docker and PyPI
- [Common problems](#common-problems)
- [Connect your git server](git-servers.md): a step-by-step guide in plain words

## Docker

LADO's image, `ghcr.io/ladohq/lado:<version>`, holds LADO, tmux, git, gh, the ssh client
and the four agent CLIs at the versions LADO is tested with: nothing to install but
Docker. It runs the web UI on this computer's loopback; the agents work in your workspace
folder, which the container sees at the same path as your computer, so their commits and
worktrees are yours too. The image holds no one's keys or logins: you give your own at run
time (a login inside, your git servers' tokens, a secrets folder if you want one). Compose keeps
every setting in `.env`, so an update is a new `compose.yaml` and one line;
[`docker run`](#with-docker-run) works too. One command does all of it for you, or you do
the steps [by hand](#by-hand).

The headers of [docker/compose.yaml](../docker/compose.yaml) and
[docker/Dockerfile](../docker/Dockerfile) are the reference; this guide repeats the steps
you run.

### Prerequisites

- **macOS**: [Docker Desktop](https://www.docker.com/products/docker-desktop/).
- **Linux**: Docker Engine with the compose plugin (`docker compose version` answers);
  `curl -fsSL https://get.docker.com | sh` installs both.
- **Windows**: Docker Desktop with its WSL 2 backend, and Ubuntu in WSL; see
  [Docker on Windows](#docker-on-windows).

### Install with one command

On macOS and Linux, in a terminal:

```bash
curl -fsSL https://github.com/ladohq/lado/releases/latest/download/install.sh | sh
```

On Windows, in PowerShell ([Docker on Windows](#docker-on-windows)):

```powershell
irm https://github.com/ladohq/lado/releases/latest/download/install.ps1 | iex
```

It checks that Docker runs (on a Mac it starts Docker Desktop and waits for it; without
Docker it stops and says where to get it: it never installs Docker), then asks only what
your computer cannot tell it:

- the workspace folder, the only one the agents see (Enter takes `~/workspace`, made when
  missing);
- git's name and email for the agents' commits, only when `git config --global` has none;
- whether to open LADO on your phone too, after a warning of what that opens (Enter is no;
  see [Open LADO on your phone](#open-lado-on-your-phone)).

It writes `.env` in `~/lado-docker` (the version is its release's; the port 8765, or the
next free one), downloads its release's `compose.yaml`
next to it, starts LADO, waits for it, prints the UI's link and opens it in your browser.
Keep the link as a bookmark: its key stays the same across restarts and updates. A
variable `LADO_*` or `COMPOSE_*` of your shell never reaches its compose; it names them,
since they would beat `.env` when you run `docker compose` by hand there.

Run the same command again to update: it [updates the container](#update-the-container) to
its release, keeping `.env`, `secrets/` and the home volume, and opens the link; with the
same version it only starts LADO. It never goes back to an older version. Its options
(`sh -s -- --help` lists them): `--yes` asks nothing and takes every default (no phone),
`--phone` and `--no-phone` answer the phone's question beforehand (on an update too),
`--no-open` only prints the link.

To read the script before it runs, download it, read it, then run it:

```bash
curl -fsSLO https://github.com/ladohq/lado/releases/latest/download/install.sh
less install.sh
sh install.sh
```

In PowerShell the same, and the way when an antivirus stops `iex`:

```powershell
irm https://github.com/ladohq/lado/releases/latest/download/install.ps1 -OutFile install.ps1
powershell -ExecutionPolicy Bypass -File install.ps1
```

A stop says what failed and what to do, in a line `lado install: …`; it leaves `.env` and
`compose.yaml` as they were. What it does not understand it never changes: a
`compose.yaml` without `.env`, an `.env` without `LADO_VERSION` or with a development
version, or LADO's container made from another folder (a LADO you set up by hand
elsewhere); update those as below.

### Docker on Windows

LADO runs in Ubuntu inside WSL 2, with Docker Desktop's Docker. Its workspace is a folder
of Ubuntu (e.g. `/home/ann/workspace`): the container sees the workspace at the same path
as the computer, and a `C:\` path does not exist in it. In PowerShell, with no
administrator rights:

```powershell
irm https://github.com/ladohq/lado/releases/latest/download/install.ps1 | iex
```

It checks Docker Desktop first: not installed, it names its
[download page](https://www.docker.com/products/docker-desktop/) (keep its default, the
WSL 2 backend); not running, it starts it and waits up to 2 minutes. Then it looks for
Ubuntu in WSL (Docker Desktop's own `docker-desktop` does not count). With none, it offers
`wsl --install -d Ubuntu`, which may ask for administrator rights and a restart; then open
Ubuntu from the Start menu once, make its user, and run the same command again. Docker
must answer inside Ubuntu: when it does not, the script names Docker Desktop's Settings →
Resources → WSL integration, to switch on for Ubuntu. Then it runs its release's
`install.sh` in Ubuntu: the same questions, asked in PowerShell, and LADO's link opens in
Windows' browser. The folder `~/lado-docker` is Ubuntu's, and the commands of this guide
run in Ubuntu's terminal. The switches `-Yes`, `-Phone` and `-NoPhone` are `--yes`,
`--phone` and `--no-phone`:

```powershell
& ([scriptblock]::Create((irm https://github.com/ladohq/lado/releases/latest/download/install.ps1))) -Yes
```

The phone reaches LADO by the Windows computer's name; Windows may ask whether Docker
Desktop may take connections through its firewall: allow it for private networks.

### By hand

The steps the installer runs, for a LADO you set up yourself, a second one, or to see what
it does. Docker as in [Prerequisites](#prerequisites).

### Check the shell

A variable set in your shell beats the same one in `.env`: a `LADO_VERSION` left from an
earlier try runs that version, whatever `.env` says. Look first, and unset what you find:

```bash
env | grep -E '^(LADO|COMPOSE)_'
unset LADO_VERSION LADO_WORKSPACE LADO_PROJECTS LADO_PORT LADO_IMAGE COMPOSE_PROJECT_NAME   # each name printed
```

### Get compose.yaml and write .env

A folder of its own for this LADO, with the compose file of the latest release:

```bash
mkdir ~/lado-docker && cd ~/lado-docker
curl -fLO https://github.com/ladohq/lado/releases/latest/download/compose.yaml
```

Next to it, a file `.env` with your settings; compose reads it for every command run in
this folder. On a Mac:

```ini
LADO_VERSION=<version>              # the LADO version to run, e.g. the latest release's
LADO_WORKSPACE=/Users/ann/workspace # your workspace folder, a full path
LADO_PORT=8765                      # the UI's port on this computer
LADO_GIT_NAME="Ann Lee"             # git's identity for the agents' commits
LADO_GIT_EMAIL=ann@example.com
# LADO_LISTEN=0.0.0.0               # a phone too: see Open LADO on your phone
# LADO_PUBLIC_HOST=ann-mbp.local
# LADO_GUIDE=0                      # the UI's guide never starts by itself
```

On Linux:

```ini
LADO_VERSION=<version>              # the LADO version to run, e.g. the latest release's
LADO_WORKSPACE=/home/ann/workspace  # your workspace folder, a full path
LADO_PORT=8765                      # the UI's port on this computer
LADO_GIT_NAME="Ann Lee"             # git's identity for the agents' commits
LADO_GIT_EMAIL=ann@example.com
# LADO_LISTEN=0.0.0.0               # a phone too: see Open LADO on your phone
# LADO_PUBLIC_HOST=ann-laptop.local
# LADO_GUIDE=0                      # the UI's guide never starts by itself
```

`<version>` is a LADO version without `v`, e.g. the newest on the
[releases page](https://github.com/ladohq/lado/releases). `LADO_WORKSPACE` is the only
folder of your computer the agents see; an `.env` that names it `LADO_PROJECTS`, its name
before 0.43.0, is still accepted. The folder must exist: compose never makes it. For the
examples above:

```bash
mkdir -p ~/workspace
```

The container has no ssh: git reaches your servers over https with the tokens of
Settings → Git servers ([git over ssh](#git-over-ssh)). An `.env` of a version before
0.48.0 may still name `LADO_SSH_AGENT`; it changes nothing now.

### Start

```bash
docker compose up -d
docker compose exec lado lado ui --no-open   # the UI's link with its token
```

Open the link in your browser. `docker compose logs lado` shows what the container says,
its warnings too.

### The agents' variables

Optional: many agents need none, since Claude Code, gh, OpenCode and Kilo can log in inside
the container (below). Tokens and keys for the agents are files in a folder `secrets/`,
one per variable: the file's name is the variable's, its content the value. To give them,
add a line to `.env`:

```ini
LADO_SECRETS=./secrets
```

then make the folder, readable only by you, and start again:

```bash
mkdir -m 700 secrets
docker compose up -d
```

With `LADO_SECRETS` set, compose refuses to start while the folder is missing rather than
make it; without it the container has none and says nothing about it
(`docker compose exec lado lado doctor` says how to give them). LADO reads the files at
each agent's start, so a new file reaches the next agent with no restart; they never show
in `docker inspect`, and `lado doctor` lists the names it uses. For example, a kit's key:

```bash
printf %s "$KEY" > secrets/YOUGILE_API_KEY
```

LADO's own git uses the folder as well, read at each call: a kit, skill pack or marketplace
of a private repository, and a clone by URL from the UI (New session → Clone). Your GitHub
token does not go here: GitHub, like your other git servers, is signed in to in Settings →
Git servers (below, GitHub and your git servers).

#### GitHub and your git servers

New to git servers? [Connect your git server](git-servers.md) walks through it step by step;
this section is the reference.

GitHub, GitHub Enterprise and GitLab are signed in to in the UI's Settings → Git servers, or
with `docker compose exec -it lado lado git-server add github.com --token` (the token typed
without echo; make one at https://github.com/settings/tokens with the scope `repo`). The
agents' git and `gh` then use that token, and nothing else: a `GH_TOKEN` in `secrets/`, in a
project or in your shell, and `gh auth login`, are not used ([cli.md](cli.md), `lado
git-server`). `repo` is the minimum; add `read:org` when the agents run `gh` on pull
requests of an organization's repository, and `workflow` when they push `.github/workflows/`.
A saved server's ssh addresses (`git@github.com:…`) go over https with its token too.

**GitLab** (gitlab.com or your company's) is added the same way, by its address: Settings →
Git servers → Add server, or `docker compose exec -it lado lado git-server add
https://gitlab.example.com --token`. Make the token at
`<address>/-/user_settings/personal_access_tokens` with the scope `api`: git alone needs
`read_repository`, `write_repository` and `read_api`, but the agents open merge requests
with `glab`, which needs `api`. Check in Settings (or `lado git-server check <address>`) says
`Works: GitLab, signed in as <you>, may clone and push.`; with a token without `api` it adds
`glab cannot open merge requests: the token lacks api`, and `lado doctor` warns. The image has
`glab`, and each agent's `glab` is signed in to every saved GitLab with its token and, when
you trusted it, its certificate, for that server alone; your own glab configuration is not
read or changed. Every agent is told in one line on which server its repository is and which
tool goes with it (`glab` for GitLab's merge requests, `gh` for GitHub's pull requests), so a
kit need not say it. `glab auth status` in an agent says it is logged in, with glab's own note
`No token found`: the token reaches glab as a header from LADO, not from a file. A
`GITLAB_TOKEN` in `secrets/`, in a project or in your shell, and `glab auth login`, are not
used; `lado doctor` names them. An `OAUTH_TOKEN` there does reach the agents, as other tools
read it too, and their glab would send it to a GitLab not in the list: `lado doctor` warns.

A company's server whose certificate the computer, or LADO's container, does not trust is
trusted from its Check in Settings → Git servers: LADO shows the authority that signed it with
its fingerprint, and Trust makes LADO and the agents' git trust it for that server alone;
nothing is added to the image or the computer. Or ask your IT department for the company's
root certificate as PEM (a text file starting with `-----BEGIN CERTIFICATE-----`, often
`.pem` or `.crt`; a binary DER `.crt` is refused) and give it: `lado git-server certificate
<address> <file>`. The agents' `gh` does not get it ([cli.md](cli.md)).

Agents reach github.com only with the token of its row `https://github.com` in Settings → Git
servers: add it there once. A `GH_TOKEN` in `secrets/` or `gh auth login` inside is not used;
`lado doctor` names it as set but not used. Coming from 0.48.0 or 0.49, the row that version
took over from that login stays as it is. Coming from a version before 0.48.0, add github.com
in Settings → Git servers after the upgrade. The old `secrets/GH_TOKEN` and `gh`'s login are
left as they were, so going back to the version before works as before; remove them yourself
when you no longer need them.

**Local models.** A model server you run yourself (LM Studio, Ollama, LiteLLM) is added in
Settings → Model servers or with `lado model-server add`. OpenCode and Kilo CLI agents then have its
models beside their own, in `/model` under `LADO · <server>`, and a session can start on one: pick
it in the launch window, or `lado start --model "<name>"`. Its key stays out of every config: it
reaches the agents only in their environment. Claude Code runs on a server that speaks Anthropic's
API and Codex on one with the Responses API, as the next paragraphs say. Before a session starts,
LADO asks the server of the
model it starts on: one that does not answer stops the start, and a server of another model does
not. In LADO's container `localhost` is the container itself: a server on your machine is
`http://host.docker.internal:<port>`, for LM Studio `http://host.docker.internal:1234`. The server
must listen beyond its own loopback (LM Studio: Serve on Local Network). A key sent over plain
`http://` to an address outside your machine and network is warned about before the start.

**Claude Code on a model server.** A Claude Code model saved on a server that proves Anthropic's
Messages API (`lado model-server probe` names it; Ollama, LM Studio and LiteLLM document this API,
but LADO was tested only on a fake server of it, so check yours once) starts its agent there: pick
it in the launch window, or `lado start --provider claude --model "<name>"`. What to expect:

- The model takes the agent's whole process: `/model` shows Default and that model, nothing of
  Anthropic's. A subagent that asks for `haiku` runs on it too. For another model, of this server
  or another, or a built-in one, the supervisor starts a worker with `spawn_worker(model=…)`; each
  agent has its own server and key.
- Enter on a row of `/model` writes `model` into your own `~/.claude/settings.json`, which every
  Claude Code on the machine then reads; `s` there changes this session alone. Prefer `s`.
- It needs no Claude login, and nothing of yours goes to the server: not your login, not
  `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN`, not a key, token, `apiKeyHelper` or address in
  your `~/.claude/settings.json`. The server gets its own key, or the word `no-key` if it has none.
  A built-in worker of the same session needs the login as usual. Without a login the launch
  window offers Claude Code only when its default model in Settings → Agent CLIs is on a server; any
  other start or resume goes through `lado start --provider claude --model "<name>"`.
- The agent's page, `lado ls` and `list_agents` name the saved model, its server and who chose it,
  while the agent runs. A stopped agent shows the model's id.
- A model whose id Claude Code reads as its own (`sonnet`, `Opus`, `best`, `default`, in any case,
  or a name ending in `[1m]`) is refused when saved and at a start: it would never reach the server.
  Give it another id there.
- The agent keeps your `~/.claude`: your `CLAUDE.md`, skills and plugins work as usual.
- The context LADO reads from the server goes to the agent, and its answers are limited to what the
  server reports or 8K tokens, at most a quarter of the context, so that a request fits. With none
  known, Claude Code assumes 200K tokens and says so at its start: on a smaller model it compacts
  too late and asks for 32K tokens of answer, and a turn over the context may retry for hours.
- In auto mode, also one in your `~/.claude/settings.json`, Claude Code asks the agent's own model
  whether a tool is safe. LADO's tools are allowed for such an agent and do not go through that; any
  other tool is blocked when the model gives no usable answer. Use another permission mode then.
- Telemetry and the experimental betas are off for such an agent. Claude Code still tried to reach
  `downloads.claude.ai` and `github.com`, so do not take it for an agent that makes no other request.

Others: `CLAUDE_CODE_OAUTH_TOKEN` (below), a kit's key as its MCP server names it (e.g.
`YOUGILE_API_KEY`), a model provider's key for OpenCode and Kilo. Every agent of this LADO
can read every file of its `secrets/`.

#### What to expect of a small model

An agent's instructions and tools take about 21K tokens on OpenCode, 31K on Kilo
and on Claude Code from 16K to 45K, with your `CLAUDE.md`, rules and plugins, before its first word,
so a model needs a context of 32K on OpenCode, 48K on Kilo and 64K on Claude Code. At each start LADO asks the server what context the model has (LM Studio's loaded
model, Ollama's running one, a list's `max_input_tokens`, `context_length` or `max_model_len`) and tells the agent, which then
compacts in time; a model below that need is warned about in `lado start` and the launch window,
and starts all the same. A model reloaded with another context keeps the old limit until a resume.
On a model too small, the turn ends on an error in the chat, after three attempts or at once when
the server refuses the request (LM Studio); a lighter agent
for such models does not exist yet. Where to set the context: in LM Studio when you load the
model, `lms load <model> --context-length 65536`; in Ollama with `OLLAMA_CONTEXT_LENGTH=65536 ollama
serve` or the slider in the app's settings, and `ollama ps` shows what a running model has; in
LiteLLM, `max_input_tokens` of the model in its config says what the model behind it can take. What
else to expect:

- A server that reports nothing, or a model not loaded yet, leaves the CLI with no limit: it
  compacts only when the server refuses a request. Ollama cuts a long prompt silently instead, so
  it may answer without having read all of it.
- A gateway's limit comes from its description of the model (LiteLLM: `model_info.max_input_tokens`);
  a gateway that does not describe it leaves the limit unknown.
- An Ollama model not running at the start goes with no limit, as Ollama reports only running ones.
- A server's 500 is retried by both CLIs for about 74 s before the turn ends on the error.
- A model that writes its tool calls as text calls no tool: its turn ends with no answer.
- A weak model may answer only in its terminal, not in the chat: open the agent's terminal to read
  it.
- With no way out to the internet, OpenCode's first start takes seconds on a model of a server.
  Kilo takes 12 s where outside traffic is refused, and over 140 s where packets are dropped
  silently, waiting for its own model list; no setting shortens that.
- Your own plugins, rules and `CLAUDE.md` count on Claude Code: at 65536 they can fill the context
  in the first turn. Take a model of 131072 or more, or fewer plugins.
- On a server that bills, see [A cloud provider](#a-cloud-provider).

**Codex on a model server.** A Codex model saved on a server with the Responses API runs there, with
no Codex login: an entry in the agent's own Codex home, your own config untouched, and the key only
in the agent's environment. Codex sends its MCP tools in a form not every server knows, and an agent
without them cannot talk to LADO. OpenRouter and LiteLLM keep them. LM Studio's Responses API loses
them, so LADO does not offer Codex there; put LiteLLM in front of it. Ollama, vLLM and other servers
are not checked: if a Codex agent works but never answers, this is why.

- The model takes the agent's whole process: `/model` shows that model alone.
- The agent knows the context the server reports and compacts in time. Codex has no setting for
  its output: a model that repeats without end stops at your provider's own limit, so set one.
- A refusal ends the turn in LADO's words within a few seconds of Codex's last repeat. On a 429
  Codex keeps only the status, not the server's text. On a 400 whose body is no JSON, such as a
  proxy's page, it keeps no status: the chat reads `Codex CLI's turn ended on an error` and that
  text. A 5xx passes by itself: LADO resumes the agent after a while.
- A server that goes away in the middle of a turn is no refusal: Codex waits for it without end and
  goes on when it returns, and the agent stays busy meanwhile.
- Web search and the effort of your Codex config stay off: a server may refuse or bill them.

#### A cloud provider

Add it as any server, with the address's path: `lado model-server add <name> <address> --key`, as
`https://foundation-models.api.cloud.ru/v1` or `https://openrouter.ai/api/v1`. Both were checked on
OpenCode and Kilo; Claude Code on cloud.ru's Anthropic API; Codex on OpenRouter.

- LADO reads a model's context from the provider's list, and limits answers to what it reports, or
  to 32K tokens on a context of 128K or more; on Claude Code to 16K at most, so that a request at
  its compaction still fits the context. A provider that lists no context is warned about at the
  start: the agent then compacts late and its answers have no limit.
- A Claude agent on a server names no effort: your `effortLevel` stays out of its requests, as a
  model may refuse it.
- **A large context costs money.** The agent compacts only near the model's context: on a 1M model
  late requests carry up to a million tokens. Prefer a model of 128K to 256K. LADO has no limit of
  your own to set yet.
- **What it costs.** LADO does not show what a session spent. Look in the provider's console
  (cloud.ru) or Activity (OpenRouter); Kilo's TUI shows OpenRouter's cost; Claude Code has `/cost`,
  its own count, not compared with a bill.
- **Refusals.** Any 4xx but 408 ends the agent's turn and the chat says why with the status and the
  server's text, once the CLI's own repeats are spent; on a 404 Claude Code gives its own words
  instead of the server's. cloud.ru answers a wrong key with 400, and
  does not check the key when you add the server: the first turn says so. Nothing repeats by itself after that: a run waits for you or the lead, also at
  night. On a 429 with no `Retry-After` the repeats take about 70 s on all three CLIs; on a 401
  or 403 OpenCode and Kilo stop at once, Claude Code after about 150 s. A provider's `Retry-After` makes
  them longer: OpenCode and Kilo wait what it names before each of about five repeats (100 s at
  20 s, so nearly an hour at 600 s), and until then the agent is busy and the chat says nothing.
  Claude Code took 160 s at 20 s, and stops at once at 600 s. Codex stops after 6 requests in about
  6 s on a fake server with `Retry-After: 1`, 12 in its terminal; a long `Retry-After` was not
  checked on it. Claude Code's TUI repeats its request
  for the session's title too, so a refusing provider may count about twice its requests.
- **Claude Code with your plugins.** Your own plugins, rules and `CLAUDE.md` count: at 65536 they can
  fill the context in the first turn. Take a model of 131072 or more, or fewer plugins.
- A key the provider repeats in an error is removed from LADO's texts, not from the CLI's terminal
  or its own files.
- A model can fail through a CLI with no error at all: llama-3.3 on cloud.ru's Anthropic API writes
  its tool calls as text, and gpt-oss after a compaction took the tools for forbidden. LADO cannot
  see this, so watch the first session on a new model.

#### A variable of one project

A variable only one project's agents should get, or with another value there (a board's
address, a local model's), is set per project instead, no file needed: `docker compose exec
lado lado project set <project> NAME VALUE` ([cli.md](cli.md)); the project's value wins
over the folder's for that project's sessions. A key one project's agents should get (each
client's own board) is set as the project's secret, typed without echo or piped in, never on
the command line:

```bash
docker compose exec -it lado lado project set <project> YOUGILE_API_KEY --secret
```

A project's variables also serve LADO's own clone into the project: `lado project repo add`
and the project page's Add repository with its branch list. A project's `GH_TOKEN` is not
used: GitHub's token is the one of Settings → Git servers, for every project.

LADO keeps it in its home volume (`~/.lado/projects/<project>/secrets/`), shows only its
name (`lado project show`), and removes it with `lado project unset` or with the project. A
backup of the home volume holds the projects' secrets: keep it as you keep the keys. The
projects of one LADO are no security boundary: an agent of one project can read another's
secrets. For clients that must not mix, run a separate LADO.

### Log in to the agent CLIs

Logins made inside the container stay on its home volume, through updates.

The easiest way is the UI, also from a phone: **Settings → Agent CLIs**
shows for each CLI whether it is logged in, how and from where ("Logged in · Subscription
(token) · LADO's secret"). For Claude Code, **Log in…** asks how you pay for Claude:
**Subscription** (Claude Pro or Max): run `claude setup-token` on any computer where
Claude Code is installed and paste the token it prints; **Pay per use**: paste an API key
from console.anthropic.com. LADO keeps it as its own secret, in place of the other one,
and gives it to every agent; **Log out…** there removes it. LADO runs no Claude Code login
itself. For Codex, **Log in…** asks how you pay for Codex: **ChatGPT plan** (Plus, Pro,
Business or Enterprise): **Get a sign-in code** shows a link and a one-time code, which you
enter on any device; **ChatGPT Business or Enterprise — access token**: paste a token your
workspace admin made in ChatGPT's admin console; **Pay per use**: paste an OpenAI API key.
The sign-in code goes to Codex's own login file in the home volume, which every Codex agent
and your own Codex in the container share; a token or a key is LADO's secret. A Codex agent
needs a login only on OpenAI's models (Codex's default); with a local model it starts
without. OpenCode and Kilo open their own login there. A session started before the login
waits in **Needs you** ("Claude Code is not logged in") and starts by itself once you log
in.

Each place a login can come from overrides the one before: Claude Code's own login file,
then the login shell, the outside folder (`secrets/`), LADO's secrets (the page), and a
project's own. The one that sets a token or a key gives the whole login: a key in
`secrets/` and a token pasted on the page give the agents the token only. The terminal
ways:

- **Claude Code**: log in once inside, as on your computer (it prints a link to open in
  your browser and asks for the code it shows):

  ```bash
  docker compose exec -it lado claude
  ```

  Then `/exit`. Any token or key overrides that login; `docker compose exec -it lado claude
  auth logout` removes it. Or, instead, a long-lived token: run `claude setup-token` on your
  computer and put what it prints in `secrets/CLAUDE_CODE_OAUTH_TOKEN` (`printf %s
  '<token>' > secrets/CLAUDE_CODE_OAUTH_TOKEN`, with [the folder](#the-agents-variables)
  given).
- **OpenCode and Kilo**: `docker compose exec -it lado opencode auth login` or
  `docker compose exec -it lado kilo auth login`, or the model provider's key in `secrets/`.
- **Codex**: `docker compose exec -it lado codex login --device-auth` (a link and a
  one-time code), or a token or key in `secrets/`: `CODEX_ACCESS_TOKEN` (ChatGPT Business
  or Enterprise) or `OPENAI_API_KEY`. Every Codex agent shares that login; a token or key
  overrides it, and `docker compose exec -it lado codex logout` removes it.

### git over ssh

The container has no ssh: no ssh key, no ssh agent of your computer, and no ssh to other
machines from an agent. A server saved in Settings → Git servers takes its ssh addresses
(`git@<host>:…`, `ssh://git@<host>/…`) over https with its token, so **Clone from URL**,
the agents' pushes and `gh` work on `git@github.com:…` once github.com is saved. An ssh
address of a host no server is saved for fails, and the window offers **Add git server ↗**
(in the terminal: `lado git-server add https://<host> --token`); an ssh address on another
port or with another user than `git` needs the repository's https address instead. For
ssh from the agents, run LADO without Docker ([macOS](#macos), [Linux](#linux)).

### Your first session

In the UI, **Launch**: **Where** starts in your workspace; pick a repository there (it
needs a first commit), or **Clone from URL**, which clones into it. No repository yet? Your
first window opens in **From scratch**: type a name, and LADO makes a new folder with an
empty git repository there (no GitHub needed). A folder outside the
workspace lives only in the container: the window warns about it. Choose the agent
CLI and press **Start session**.

Claude Code asks whether to trust a repository it has not seen before its first answer, in
every permission mode. So LADO records Claude Code's trust in the repository a session
starts in, before its first agent starts, and Claude Code does not ask; the session's log
says so. The workers' worktrees are covered, and the trust is remembered on the home
volume. A trusted repository's own Claude Code settings (`.claude/`) run without a
question, and LADO enables the MCP servers of its `.mcp.json` for its Claude agents, so
Claude Code does not ask about them either: start sessions only in repositories whose
settings and servers you accept.

When LADO cannot record the trust (Claude Code's config cannot be written or read), Claude
Code asks, and the agent waits in **Needs you** meanwhile, which says why and what to
answer: open its terminal and choose "Yes, I trust this folder"; Enter alone answers "No,
exit" and closes the agent.

### Open LADO on your phone

The container publishes the UI on this computer's loopback only. The installer asks
whether to open it to your phone, and `--phone` (on an update too) writes the two lines
below with this computer's name: on a Mac `<LocalHostName>.local`, from WSL the Windows
computer's name with `.local`, on Linux `<hostname>.local` when avahi runs, else the
computer's current address, which may change with the network; `--no-phone` removes them.
By hand, to open it from a phone or another computer on your network, add two lines to
`.env`, then start again:

```ini
LADO_LISTEN=0.0.0.0              # let the other devices of your network in
LADO_PUBLIC_HOST=ann-mbp.local   # this computer's name (or address), for the link
```

```bash
docker compose up -d
```

Inside its container LADO cannot learn this computer's name or address, so
`LADO_PUBLIC_HOST` gives it; or publish on one address instead of both lines:
`LADO_LISTEN=192.168.1.23`. Then in the UI: `live` (top right) → the QR-code icon, **Open on
another device**: scan the QR code with the phone's camera, or **Copy link** and send it.
`docker compose exec lado lado ui --no-open` prints the same link on its stderr, as
`From another machine: …`.

The link holds the token: whoever has it can run commands as you, and it travels
unencrypted (plain HTTP). Use it only on a network you trust. With `LADO_LISTEN=0.0.0.0`
a laptop is open on every network it joins: café Wi-Fi too. To take access back, **New
link…** in the same dialog logs out everyone who opened LADO with the old link, without a
restart; this browser stays in.

### The repositories' toolchains

The image has git, Node.js 26, uv and uvx, `make`, `gcc` and `g++`, the agents' everyday tools
(`jq`, `rg`, `unzip`, `zip`, `xz`, `bzip2`, `patch`, `file`, `rsync`, `sqlite3`, `tree`,
`lsof`, `nc`), openspec, `python3` and `python`, and [mise](https://mise.jdx.dev) for the
rest. An agent that needs a tool the repository lacks (Go,
Rust, Java, a Python, ...) installs it with mise by itself: by the repository's version files
(`.tool-versions`, `mise.toml`, `.go-version`, `.java-version`, `.python-version`,
`.ruby-version`) when they name it, otherwise as `<tool>@<version>`, which it runs with
`mise exec`. A `go.mod` names a Go by its `toolchain` line, or by an exact `go` line
(`go 1.23.4`) when it has none; a `go` line without the patch (`go 1.23`) is a minimum and is
not read. It adds no file to the repository unless you ask. What mise installs lives on the
home volume, so it stays for every agent of this LADO, after `docker compose up -d
--force-recreate` and after an update; a second LADO has its own home volume and its own
tools.

- A tool by hand, the default for every agent of this LADO where no version file names one:
  `docker compose exec lado mise use -g go@1.23`. An agent leaves this to the supervisor; a
  worker asks it.
- The agents always run on the image's Node 26, also where `.nvmrc` or a version file names
  another (Kilo, Codex and the kits' MCP servers run on it). A repository's other Node runs
  through mise: `mise exec node@20 -- npm test`.
- `python3` and `python` are the image's Python 3.13, the one LADO runs on, unless the
  repository's version file or `mise use -g` names another: then mise's answers. No agent
  can change the image's Python (pip refuses it); a repository's packages go into a virtual
  environment (`python3 -m venv`, `uv`).
- openspec is the image's, at the version the image pins, with its usage statistics and
  update check off (`OPENSPEC_TELEMETRY=0`, `OPENSPEC_NO_UPDATE_CHECK=1`). One installed
  through mise stays on the home volume and is shadowed by the image's; a newer openspec
  comes with a newer image.
- A repository's `mise.toml` under the workspace needs no `mise trust`.
- A tool the image lacks, such as `shellcheck`, comes through mise:
  `mise exec shellcheck@latest -- shellcheck script.sh`.
- An agent's `npm install -g` and `uv tool install` go to `~/.local` on the home volume and
  stay over an update too.
- The system libraries of Playwright's Chromium are in the image, so a repository's browser
  tests (LADO's own `make test-ui`) run headless; the browser itself is not:
  `make browser` (`playwright install chromium`) puts it on the home volume, at the
  repository's own Playwright version.
- What is not covered: other system packages (`apt`) and databases (PostgreSQL, Redis, ...).
  An agent says so instead of installing them.
- An old version takes room on the home volume until you remove it:
  `docker compose exec lado mise ls`, then `docker compose exec lado mise uninstall go@1.22.5`.

### Update the container

A new version of LADO in Docker is a new image: `lado update` and the web UI's **Update…**
do not update a container, and say so. LADO still tells you when one is out:
`docker compose exec lado lado ls` prints `LADO X.Y.Z is available: a new image updates
LADO in a container (ghcr.io/ladohq/lado:X.Y.Z)`, and the web UI shows `↑ X.Y.Z` next to
`live`. The versions are on the [releases page](https://github.com/ladohq/lado/releases).

Installed with the installer: run its command again (on Windows its PowerShell line). It
does the steps below for its release, the newest, and changes only `LADO_VERSION` in
`.env`:

```bash
curl -fsSL https://github.com/ladohq/lado/releases/latest/download/install.sh | sh
```

By hand, in the folder of your `compose.yaml`: keep a copy of yours, download the new version's in
place of it (`<version>` is the new number as `.env` has it; the address puts a `v` before
it), set the new `LADO_VERSION` in `.env`, then start (compose pulls that version's image):

```bash
cp compose.yaml compose.yaml.bak
curl -fLO https://github.com/ladohq/lado/releases/download/v<version>/compose.yaml
docker compose up -d
```

Every update takes its version's `compose.yaml`, since a release may add a mount or a
setting to it: 0.40.0 added git's identity and the secrets folder, which an older file
does not give the container. `.env`, `secrets/` and the home volume stay. A
change you made to `compose.yaml` by hand is replaced: `diff compose.yaml.bak
compose.yaml` shows it, carry it over to the new file (your settings belong in `.env`,
which stays). With several LADOs on this computer, update each in its own folder, with its
own `.env`; nothing here touches another one's container or volume. An `.env` with
`LADO_PROJECTS`, the workspace's name before 0.43.0, keeps working; renaming it to
`LADO_WORKSPACE` is optional, and `LADO_WORKSPACE` wins when both are set.

What happens:

- Compose pulls `ghcr.io/ladohq/lado:<new version>`, stops the old container and starts a
  new one on the same home volume.
- The running sessions stop with the old container, as `lado stop` would, and resume in
  the new one. Each agent starts a new conversation, a busy one loses its current turn,
  and each resumed supervisor takes one model turn: update while your agents are idle.
  For a few seconds after the start `lado ls` may still show a session as `tmux session
  is gone`: the sessions resume one by one, and `docker compose logs lado` says
  `resumed session "<name>"` for each.
- The new LADO upgrades its database at its start, after a backup
  (`~/.lado/backups/lado.db.schema-<N>` on the home volume; `docker compose logs lado`
  names it).
- Logins made inside, kits, sessions and their history, git's identity and the files of
  `secrets/` stay; your workspace is not touched.
- The old image keeps its tag, so going back is the version before in `.env` (below).
- A new image may bring a new major version of Node: 0.52.0 moved to Node 26. npm packages
  with native modules that agents installed with `npm install -g`, and `node_modules` built
  in the container, were built for the old one and may fail to load: reinstall them
  (`docker compose exec lado npm install -g <package>`) or run `npm rebuild` in the
  repository's folder.

`docker compose exec lado lado --version` shows the version that runs. The commands of
another `.env` (a second LADO) run in its own folder and leave this one as it is.

### Go back to the version before

Put the version you had before back in `.env`; the way back keeps the `compose.yaml` you
have (an older LADO ignores the mounts and settings it does not know). Then, with `<N>`
from the backup's name (what LADO did since the upgrade is lost):

```bash
docker compose down
docker compose run --rm lado sh -c 'cd ~/.lado && rm -f lado.db-wal lado.db-shm && cp backups/lado.db.schema-<N> lado.db'
docker compose up -d
```

When an upgrade's migration failed, the database is as it was: the first and the last
command do it.

Going back to a version before 0.48.0 with its ssh agent: the `compose.yaml` you have binds
no ssh agent, so put that version's back too, `cp compose.yaml.bak compose.yaml`, before
`docker compose up -d` (`LADO_SSH_AGENT` stays in `.env` for it).

Going back to a version before 0.45.0 forgets your model servers, models and default models,
and their keys stay in `~/.lado/model-servers/` of the home volume. Remove them when you no
longer need them: `docker compose run --rm lado sh -c 'rm -rf ~/.lado/model-servers'`.
Going back to a version without git servers leaves their tokens in `~/.lado/git-servers/`
the same way: `docker compose run --rm lado sh -c 'rm -rf ~/.lado/git-servers'`.

### A second LADO

Another folder with a copy of `compose.yaml`, a `secrets/` of its own or none, and an
`.env` that adds its own `COMPOSE_PROJECT_NAME` and port:

```ini
COMPOSE_PROJECT_NAME=lado-2
LADO_PORT=8766
LADO_VERSION=<version>
LADO_WORKSPACE=/Users/ann/work
```

It has its own container, home volume, logins and version: updating or removing one leaves
the other as it is. Run each one's commands in its own folder.

### The sessions and the container

`docker compose down` (or `stop`, or Docker's own end) stops the container's sessions, as
`lado stop` would; `docker compose up -d` (or `start`) resumes them, also after an update or
a crash. Sessions you stopped yourself stay stopped. Each resumed session's supervisor takes
one model turn at its start. The agents reach LADO through the container's server, as on
any install ([LADO's server](#lados-server)): the container's start resumes every session
so.

### Remove it

From its folder: the container, then its home volume by name. The volume is
`<project>_home`: `lado_home`, or `lado-2_home` for `COMPOSE_PROJECT_NAME=lado-2`. Look
before you remove:

```bash
docker compose down
docker volume ls --filter name='^lado_home$'   # exactly this name
docker volume rm lado_home
```

The volume holds LADO's sessions and the logins made inside; your workspace stays. The image
too, if no other container uses it: `docker image rm ghcr.io/ladohq/lado:<version>`.
Nothing here touches another LADO's container or volume.

### With docker run

The same image with one command; an update is that command again with the new version
(the [Dockerfile's header](../docker/Dockerfile) has the rest):

```bash
docker run -d --name lado -p 127.0.0.1:8765:8765 -v lado-home:/home/lado \
  -v "$HOME/workspace:$HOME/workspace" -e LADO_REPOS="$HOME/workspace" \
  -e LADO_GIT_NAME="Ann Lee" -e LADO_GIT_EMAIL=ann@example.com \
  ghcr.io/ladohq/lado:<version>
docker exec lado lado ui --no-open   # the UI's link with its token
```

The agents' variables: `mkdir -m 700 secrets` and `-v "$PWD/secrets:/run/secrets:ro"` added
to the `docker run`.

### If something goes wrong in Docker

The image brings tmux, git and the agent CLIs at their tested versions, so there is no
`lado doctor` step to install anything. When something is off, it is the first look:
`docker compose exec lado lado doctor` says whether the workspace is there and
writable, which files of `secrets/` the agents get (names only) and which are not used, and
which agent CLIs run. `docker compose logs lado` has the container's own warnings (git's
identity, the workspace).

- **Another version, port or folder than `.env` says**: a variable of your shell beats
  `.env`. `env | grep -E '^(LADO|COMPOSE)_'`, `unset` each, and `docker compose up -d`
  again; `docker compose config` shows what compose takes.
- **`set LADO_VERSION to the LADO version to run` though `LADO_IMAGE` is set**: an older
  Compose v2 asks for it all the same. Set `LADO_VERSION` too, or update Docker.
- **A git name or email removed from `.env` stays**: it is in git's config on the home
  volume. `docker compose exec lado git config --global --unset user.name` (or
  `user.email`).
- **An agent has a token it should not**: every agent of one LADO reads every file of its
  `secrets/`. Values for some agents only need another LADO with its own folder.
- **A file in `secrets/` does not reach the agents**: `LADO_SECRETS=./secrets` is missing
  from `.env` (`lado doctor` says `/run/secrets: none`). Add it, then `docker compose up -d`.
- **No git identity or no secrets after an update from 0.39.0**: the
  `compose.yaml` is still 0.39.0's. Take the new version's, as
  [Update the container](#update-the-container) says.
- **`LADO's container has no ssh key for <host>`** at a clone: the container has no ssh.
  Add the host in Settings → Git servers (**Add git server ↗**); its `git@` addresses then
  go over https ([git over ssh](#git-over-ssh)).
- **`docker run --user root --cap-drop ALL` does not start**: drop one of them. Without
  `--user root` the server runs as the container's user anyway.
- **`could not give lado the uid and gid of LADO_REPOS's owner` or `could not give lado
  everything under /home/lado` in `docker compose logs lado`**: a container tries this
  only at its first start, so a restart does not try again. Fix the cause, then
  `docker compose down` and `docker compose up -d`: a new container tries again.
- **A session's folder that your computer does not see**: it is outside the
  workspace, on the container's home volume (the New session window and `lado start` warn).
  Put the repository under `LADO_WORKSPACE`. `~` in the container is `/home/lado`, not your
  home: type the full path.
- **An agent closed right after the session started**: LADO could not record Claude
  Code's trust (Needs you said why), and Enter on Claude Code's trust question answered
  "No, exit". Stop the session and resume it in the UI (or
  `docker compose exec lado lado stop <session>`, then
  `docker compose exec lado lado start <repository> --name <session>` with the
  repository's path in the container) and choose "Yes, I trust this folder"; see
  [Your first session](#your-first-session).
- **`Codex's sandbox cannot start here (bwrap: …): Codex agent <name> runs without it`**
  at a session's start: expected. Codex's own sandbox on Linux needs bubblewrap and an
  unprivileged user namespace, which Docker does not allow in a container, so without it
  every shell command of a Codex agent asked "retry without sandbox?". LADO starts Codex
  agents in the container without that sandbox (`--sandbox danger-full-access`, approvals
  as the session's permission mode says); the container is their boundary, as it is for
  every other agent there.
- **The UI's link is lost**: `docker compose exec lado lado ui --no-open`.
- **`No version is set for shim: go`**: neither the repository's version files nor a
  default name that tool. Add the version to the repository (`.tool-versions`: `go 1.23.4`)
  or set a default: `docker compose exec lado mise use -g go@1.23`.
- **mise refuses a Python version** (an attestation or checksum it cannot check): take
  another version, or the repository's Python through uv (`uv run`). Do not switch mise's
  checks off.
- **`Config files in ... are not trusted`**: the repository is outside the workspace.
  Move it under `LADO_WORKSPACE`, or trust it once:
  `docker compose exec lado mise trust <folder>/mise.toml`.
- **`bind source path does not exist: <path>`** at `docker compose up -d` (Docker Desktop
  may word it otherwise, naming the same path): with
  `/set-LADO_WORKSPACE-to-your-workspace-folder`, `.env` names no workspace: set
  `LADO_WORKSPACE` in it to your workspace folder, a full path. With your own folder, it
  does not exist yet: `mkdir -p <path>`, then `docker compose up -d` again.

## macOS

### Prerequisites

[Homebrew](https://brew.sh). git comes with the Xcode command line tools
(`xcode-select --install`) or from Homebrew (`brew install git`).

### Steps

1. Install tmux and uv, then LADO:

   ```bash
   brew install tmux uv
   uv tool install lado
   ```

2. Install an agent CLI and log in to it once: [Agent CLIs](#agent-clis). Codex, Kilo and
   OpenCode install with npm, which comes with Node.js: `brew install node`.
3. Check:

   ```bash
   lado doctor
   ```

   It ends with `All checks passed.` when LADO can start a session.
4. Start a session: [Your first session](#your-first-session).

### If something goes wrong

- `lado: command not found` after `uv tool install lado`: uv's tool folder is not on your
  `PATH`. Run `uv tool update-shell` and open a new terminal.
- See also [Common problems](#common-problems).

## Linux

These steps are for Debian and Ubuntu (apt). They are also the steps inside Ubuntu on
Windows: the [Windows](#windows) section refers to them.

### Prerequisites

A user that can run `sudo`.

### Steps

1. Install git, tmux and curl:

   ```bash
   sudo apt update && sudo apt install -y git tmux curl
   ```

2. Install Node.js 22 from NodeSource, for the agent CLIs from npm (Codex, Kilo,
   OpenCode):

   ```bash
   curl -fsSL https://deb.nodesource.com/setup_22.x | sudo bash -
   sudo apt install -y nodejs
   ```

3. Install uv, then LADO:

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   source ~/.local/bin/env
   uv tool install lado
   ```

   `source ~/.local/bin/env` puts uv on the `PATH` of this terminal; new terminals get it
   from your shell's startup file, which uv's installer changed.
4. Install an agent CLI, e.g. Kilo, and log in to it once ([Agent CLIs](#agent-clis)):

   ```bash
   npm install -g --prefix ~/.local @kilocode/cli
   ```

5. Check:

   ```bash
   lado doctor
   ```

   It ends with `All checks passed.` when LADO can start a session.
6. Start a session: [Your first session](#your-first-session).

### If something goes wrong

- `sudo apt install -y nodejs` fails with `trying to overwrite
  '/usr/include/node/common.gypi'`: an older Ubuntu (22.04) has Ubuntu's own Node 12
  installed. Remove it, then install again:

  ```bash
  sudo apt remove -y libnode-dev libnode72
  sudo apt install -y nodejs
  ```

- `npm install -g` without `--prefix` fails with a permission error (`EACCES`): the system
  Node installs global packages into a folder only root can write. Use
  `--prefix ~/.local`, as above, instead of `sudo`.
- `Codex's sandbox cannot start here (…): Codex agent <name> asks before each shell
  command` at a session's start: Codex's sandbox on Linux runs commands through bubblewrap,
  which needs unprivileged user namespaces, and this machine refuses them: the kernel
  (`kernel.unprivileged_userns_clone`, `user.max_user_namespaces`), AppArmor (Ubuntu
  23.10 and later restrict them for programs without a profile) or a seccomp profile. The
  agent keeps the sandbox, and each shell command waits for your answer in its terminal.
  `codex sandbox -- true` shows the same error. Either allow user namespaces for
  bubblewrap (your distribution's documentation says how, e.g. an AppArmor profile for
  `bwrap`; it changes your system's security, so decide it yourself), or start the session
  with the permission mode `bypassPermissions`, where Codex runs without its sandbox and
  without approvals. LADO's container starts Codex agents without the sandbox instead.
- See also [Common problems](#common-problems).

## Windows

LADO from PyPI runs inside WSL2, in Ubuntu. An agent CLI installed on Windows itself does
not count: install it inside Ubuntu, as below. LADO in Docker, the recommended way, is one
PowerShell command: [Docker on Windows](#docker-on-windows).

### Prerequisites

Windows 10 or 11 with WSL2 available, and an account that can run cmd as administrator.

### Steps

1. Install Ubuntu. Open **cmd as administrator** (Start → type `cmd` → right click → Run
   as administrator) and run:

   ```
   wsl --install -d Ubuntu-24.04
   ```

   Restart if Windows asks. Ubuntu's window then asks for a user name (Latin letters) and
   a password; the password is for `sudo`. Later, open Ubuntu with `wsl` in cmd or
   "Ubuntu" in the Start menu.
2. In Ubuntu, do the [Linux steps](#steps-1) 1 to 4: git, tmux and curl from apt,
   Node.js 22 (for CLIs from npm), uv and LADO, and an agent CLI with
   `npm install -g --prefix ~/.local` (Kilo there, or another one).
3. Run `lado doctor` (it ends with `All checks passed.`), then `kilo` once to log in and
   pick a model (or your CLI's login, [Agent CLIs](#agent-clis)), then start a session in
   a git repository inside Ubuntu: [Your first session](#your-first-session). Later
   updates: `lado update` ([Update](#update)).

### If something goes wrong

- `sudo apt install -y nodejs` fails with `trying to overwrite
  '/usr/include/node/common.gypi'`: see [Linux](#if-something-goes-wrong-1).
- `lado doctor` does not see an agent CLI you installed on Windows (npm in cmd or
  PowerShell, `AppData\Roaming\npm`): by design. A Windows CLI does not work inside Ubuntu,
  and LADO does not pass the Windows `PATH` to agents (`lado doctor` says so: `Windows
  PATH: not passed to agents`). Install the CLI inside Ubuntu.
- `lado doctor` warns about tmux older than 3.3: see
  [Common problems](#lado-doctor-warns-about-tmux-older-than-33).
- See also [Common problems](#common-problems).

## Agent CLIs

Install one (or more) and log in to it once by starting it in a terminal. These are the
commands `lado doctor` prints for a missing CLI:

| CLI         | Install                                                          | Command    |
|-------------|------------------------------------------------------------------|------------|
| Claude Code | see [its docs](https://docs.anthropic.com/en/docs/claude-code)   | `claude`   |
| Codex       | `npm install -g @openai/codex`                                   | `codex`    |
| Kilo        | `npm install -g @kilocode/cli`                                   | `kilo`     |
| OpenCode    | `npm install -g opencode-ai`                                     | `opencode` |

On Linux and in WSL, with Node.js from apt, add `--prefix ~/.local` to `npm install -g`
(e.g. `npm install -g --prefix ~/.local @openai/codex`): a global install into the system
Node's folder needs `sudo`, and `~/.local/bin` is already on your `PATH` (uv's installer
uses it too). On macOS with Node from Homebrew, `npm install -g` works as is.

`lado doctor` warns when a CLI's version is not the one LADO is tested with: agent status
and message delivery may break with another version.

## Your first session

LADO works on a git repository with at least one commit:

```bash
cd ~/my-repo
lado start .            # a supervisor in tmux; --provider NAME picks the agent CLI
lado ui                 # the web UI in your browser
```

No repository yet? `lado start --new ~/workspace/my-site` makes a new or empty folder a git
repository with an empty first commit and starts there; the UI's **Launch** offers the same
as **From scratch**. Either needs git to know your name and email (`lado doctor` checks it).
`lado start --help` lists the options; `lado update` installs a newer LADO later
([Update](#update)).

### LADO's server

On macOS, Linux and Windows alike, LADO's server (`lado server`, which also serves the web
UI) runs in the background whenever a session runs: `lado start` starts it if it is down
(`lado: started the LADO server for the agents: <url> (pid <n>)`), and so does an agent's
step if it stopped. The agents' hooks and LADO's tools go through it: one stuck session no
longer slows the others, and agents of new Claude Code versions start sooner. `lado ls`
and `lado doctor` say when it should run and does not; `server.log` in `~/.lado` keeps its
starts and stops. In Docker the server is the container's own process and always runs.

Update LADO with `lado update` or the UI's update button: they stop the sessions and the
server first and start them again on the new version. After an upgrade made another way
(`uv tool upgrade lado`, `pip install -U lado`) while sessions ran, restart each session
(`lado stop <name>`, then `lado start <name>`): an agent an older LADO started may not
reach the new one until then, and its `hooks.log` lines say so. The first `lado start`
also restarts the older LADO's server, which may still run.

## Update

How you update depends on how you installed LADO:

- **Docker**: a new `LADO_VERSION` in `.env`, then `docker compose up -d`, in the folder
  of your `compose.yaml`: [Update the container](#update-the-container), and back to the
  version before: [Go back to the version before](#go-back-to-the-version-before).
  `lado update` does not update a container.
- **PyPI**: `lado update`, in the terminal or the web UI, as follows.

From PyPI, `lado update` installs the latest LADO, `lado update X.Y.Z` another version.
The web UI does the same: click `live` in the top bar, then **Update…** and **Restart and
update**.

### What it does

1. It shows its plan (the version you have and the one it installs, the installer's
   command, the sessions and the UI server it restarts) and asks `Update? [y/N]`. The web
   UI shows the same plan in its window.
2. It stops your running sessions and the UI server.
3. It installs exactly that version with the installer LADO came with:
   `uv tool install lado==X.Y.Z`, or `pipx install --force lado==X.Y.Z`.
4. It checks that the installed `lado --version` is that version.
5. It starts the sessions and the UI server again, on the new version.

`lado update` keeps no copy of `lado.db` of its own and changes nothing in
`~/.lado/backups/`. The copy it relies on is the one a schema upgrade makes:
`~/.lado/backups/lado.db.schema-<N>`, `<N>` the schema before, written when the new
version first upgrades `lado.db` (its first `lado start`, `lado ui` or other command with
no session running).

`--yes` skips the question. Without a terminal (in a script) it is required: there
`lado update` refuses to go on without it. What happens to your sessions' work:
[README](../README.md#update).

### When something goes wrong

- The new version reports another version than the one asked for, or the UI server does
  not come up on it: LADO rolls back. It stops what the new version started, installs
  the old version again and starts your sessions on it. When the new version upgraded
  `lado.db`'s schema, it restores `lado.db` from `~/.lado/backups/lado.db.schema-<N>`. That
  copy missing (removed by hand), it rolls nothing back: the new version stays installed,
  as it can open `lado.db` and the old one could not, and the result names the schema and
  the missing copy.
- The installer fails: nothing changed; the sessions start again on the old version.
- Everything the update said and every command it ran, with their output, is in
  `~/.lado/update.log`.
- An update that stops half way leaves sessions stopped: `lado ls` names them, with the
  `lado start` that resumes each.

### Going back to an older version

`lado update 0.42.0` installs an older version the same way. First it learns which
`lado.db` schema that version knows, from its wheel on PyPI. When it is the schema of your
`lado.db`, nothing changes about the database. When it is older (0.42.x knows schema 31,
0.43.0 moved `lado.db` to 35), the older LADO would refuse `lado.db`, so:

- The plan warns before it asks: `lado.db` goes back to the copy
  `~/.lado/backups/lado.db.schema-31`, made when 0.43.0 upgraded it; everything LADO
  recorded since then is lost (sessions, runs, gates, messages, projects, model servers,
  models, default models, git servers, commit authors); repositories, worktrees and project folders stay
  on disk. It names the running sessions the copy does not have: they are not started
  again. It lists the folders of model server keys and of git server tokens the copy has
  no server for: they stay on disk (What stays, below). `Update? [y/N]`, or `--yes`, is your yes to that.
- After the installer and the version check it puts the copy back into `lado.db`, keeps
  the copy, says `Restored lado.db from … (schema 31)` and starts the sessions the copy
  has on 0.42.x.
- Without that copy (no upgrade wrote it, two upgrades since, removed by hand), or when it
  cannot read the version's schema from PyPI, it refuses before it stops anything and
  says why. Going back then means starting from an empty database, by hand: move
  `~/.lado/lado.db` away and update.

Going back to a version before 0.52.0 (such as 0.51.0): the sessions come back as that
version starts them, before its UI server.

`lado update` of 0.42.x and older kept its own copies, `lado.db.<version>`, in
`~/.lado/backups/`; nothing uses or removes them now: remove them by hand.

Installed otherwise (pip, below), do by hand what `lado update` does:

```bash
lado stop --all
lado server stop
pip install lado==0.42.0
cd ~/.lado && rm -f lado.db-wal lado.db-shm && cp backups/lado.db.schema-31 lado.db
```

Then start your sessions and `lado ui` again on 0.42.x.

In Docker it is [Go back to the version before](#go-back-to-the-version-before) with
`<N>` = 31.

What stays: the projects, their variables and which session is in which project are
forgotten with the database, but `<workspace>/projects/` stays with every repository in
it, and so does each project's data folder `~/.lado/projects/<id>/` with its secrets in
`secrets/`: remove it by hand when you no longer need them. Upgrading again, `lado doctor`
calls `projects/` "your own folder" and `lado project create` refuses until you move it
away; after that, `lado project create` with an id whose `~/.lado/projects/<id>/` is left
refuses (`… is left from a project <id>: remove it or choose another id`), so an old secret
is never taken over silently.

Going back to a version before 0.45.0 forgets your model servers, models and default models,
and `~/.lado/model-servers/` stays with the key of each server: remove it with
`rm -rf ~/.lado/model-servers` when you no longer need them. Upgrading again brings no server
back, and `lado doctor` calls each folder left over until you remove it. Going back to a
version that knows model servers, remove only the folders the warning listed: the others hold
the keys of servers still saved.

Going back to a version without git servers forgets them, and `~/.lado/git-servers/` stays
with each server's token: the warning lists each folder; remove them (`rm -rf
~/.lado/git-servers/<id>`) when you no longer need them. The older LADO does not use them:
git reaches those servers as it did before you added them. Upgrading again brings no server
back: add it again with `lado git-server add`.

Going back to a version before 0.48.0 forgets github.com in Settings → Git servers too. The
older LADO uses the login it used before, which LADO never changed or removed: the `GH_TOKEN`
of the outside folder (`secrets/` in Docker) or your shell, or `gh auth login`. Upgrading
again brings github.com back only when you add it again. Going back to 0.48.0 or 0.49
restores the copy made before this version's first start, with the record of the GitHub
login's takeover in it, so that version does not take the login over a second time.

### The check for a newer version

`lado ls`, `lado doctor` and the web UI look on PyPI at most once a day and say
`LADO X.Y.Z is available: lado update` (the web UI: `↑ X.Y.Z` next to `live`).
`LADO_NO_UPDATE_CHECK=1` in your environment switches the check off.

### The first-run guide

On a LADO with no model connected, the web UI shows a short guide to connecting one, setting
the commit author and starting a session, and tips the first time you meet a session, a gate,
a question or a terminal. Not now (or Esc) closes the guide for good, in every browser; the
tips stay. Help → Getting started shows it again. `LADO_GUIDE=0` in the
environment of `lado ui` (or `lado server`) keeps it from starting by itself, e.g. while you
record a video; Help → Getting started still starts it. In Docker, put `LADO_GUIDE=0` in the
`.env` next to `compose.yaml` and run `docker compose up -d` again.

### Installed otherwise

LADO updates itself only when it was installed from PyPI with `uv tool install lado` or
`pipx install lado`. Installed with pip (e.g. in a virtual environment), from a working
copy or from a git address (also through uv tool or pipx), `lado update` and the web UI
show the commands to run by hand instead: stop the sessions and the UI server, install
the version, then start them again. The install line names the installer it finds in the
environment: its `pip install lado==X.Y.Z` when it has `bin/pip`, else
`uv tool install lado==X.Y.Z` for a uv tool, else `pipx install --force lado==X.Y.Z` for
pipx; when it finds none, it is a comment saying LADO does not know the installer. The uv
and pipx lines set the folders your install uses, so the new version replaces it rather
than landing in the default ones: `UV_TOOL_DIR` and, when uv's receipt names it, the
executable's `UV_TOOL_BIN_DIR`; pipx's `PIPX_HOME`. For a
version with an older database schema, the list also puts the copy back into `lado.db`
right after the install line (as [above](#going-back-to-an-older-version) by hand), and
starts again only the sessions the copy has.

## Uninstall

```bash
lado uninstall --dry-run    # what it would do; changes nothing
lado uninstall              # shows the same plan and asks Uninstall? [y/N]
```

`--yes` skips the question; without a terminal (in a script) it is required.

### What it does

1. It stops the UI server and every session of this `LADO_HOME` (as `lado stop --all`),
   waits for their session loops and closes the web UI's terminals. LADO's tmux server
   ends with its last session; when sessions of another `LADO_HOME` run on the same tmux
   socket, it stays and the output names them.
2. In each repository a session ran in, it removes the worktrees under
   `.lado/worktrees/<session>/` and the branches `lado/<session>/*` that `lado finish`
   would remove without asking: merged into the repository's current branch, nothing
   uncommitted. It keeps every other one and prints the commands that remove it:

   ```bash
   git -C <repo> worktree remove --force <worktree>
   git -C <repo> branch -D <branch>
   ```

   Once no worktree is left, `.lado/worktrees` and its line `/.lado/worktrees/` in
   `.git/info/exclude` go too. Your repository's own files in `.lado/` (e.g. `sdlc.md`) stay.
   A repository that is gone is named and passed over.
3. It deletes `~/.lado`: the history, artifacts, installed kits and their git cache,
   backups and logs.
4. Last, it removes the program with the tool that installed it: `uv tool uninstall lado`
   or `pipx uninstall lado`. Installed with pip or run from a working copy, the program
   stays and the output says where it runs from.

`--keep-data` stops everything and removes the program, but keeps `~/.lado` and the
repositories as they are: install LADO again and `lado start <repo> --name <session>`
resumes a session with its runs and history.

With another `LADO_HOME` (`LADO_HOME=/tmp/try lado uninstall`), it stops that folder's
sessions, cleans their repositories and deletes that folder; `~/.lado` and the program
stay, since `~/.lado` may still use it, and the output prints the command that removes
the program. It never deletes `/`, your home folder or a folder above it, nor a folder
without `lado.db` that is not `~/.lado`.

It refuses, changing nothing: inside an agent, while `lado update` runs, and when
`lado.db` was made by a newer LADO (uninstall with that LADO, or by hand below). An older
`lado.db` is upgraded as `lado stop --all` upgrades it.

### What stays

- Worktrees and branches with work that is not merged, listed with their commands.
- Repositories `lado start <git-url>` cloned into the workspace (`~/workspace/` by default,
  `~/lado/` before 0.43.0), and projects' folders: they are yours.
- tmux, uv, git and the agent CLIs.
- The agent CLIs' own records of the folders they ran in. LADO removes nothing there, and
  writes only Claude Code's trust:
  - Claude Code: the folder's entry in `~/.claude.json` (`projects`, with the trust LADO
    recorded for a session's repository; so a LADO installed again is not asked again) and
    its conversations in `~/.claude/projects/`.
  - Codex: nothing of LADO's agents; their Codex home was LADO's own, under `~/.lado`.
  - OpenCode and Kilo: their sessions in their data folders, `~/.local/share/opencode/`
    and `~/.local/share/kilo/`.

### By hand

For a LADO before 0.37 (no `lado uninstall`) or one installed with pip:

```bash
lado stop --all
lado server stop
sqlite3 ~/.lado/lado.db 'SELECT DISTINCT repo FROM sessions'   # the repositories
```

In each repository: `git worktree list` and `git branch --list 'lado/*'`; remove each
worktree under `.lado/worktrees/` and its branch whose work you do not need
(`git worktree remove <path>`, `git branch -D <branch>`), then the line
`/.lado/worktrees/` from `.git/info/exclude`. Then:

```bash
rm -rf ~/.lado
uv tool uninstall lado      # or: pipx uninstall lado, or pip uninstall lado
```

### Testing an upgrade as a new user meets it

```bash
lado uninstall --yes            # the machine as a new user's, but the agent CLIs' records
uv tool install lado==0.36.0    # the release users have
lado start ~/work/app           # use it as a user would
lado update                     # the upgrade under test
```

## Common problems

### `lado doctor` warns about tmux older than 3.3

Ubuntu 22.04 has tmux 3.2a. LADO works; gate popups have no coloured border. Ubuntu 24.04
has a newer tmux. Before 3.2 there are no gate popups (gates show only in `lado ls`) and no
agent terminals in the web UI.

### `git is not installed or not on PATH`

LADO runs git itself (`lado start`, the UI's New session window, `lado kits add`), on the
`PATH` of the terminal or of the server you started it from. On macOS install the Xcode
command line tools, `xcode-select --install` (or `brew install git`); on Linux and WSL
`sudo apt install git` (or your distribution's package manager). Then run `lado doctor`
again: its `git` line names the version it found.

### `git does not run: xcrun: error: invalid active developer path`

On a Mac without the Xcode command line tools, `/usr/bin/git` is only a stub that asks for
them. Run `xcode-select --install`, then `lado doctor` again. Before LADO 0.36 this showed
as "not inside a git repository".

### `lado doctor` warns about git older than 2.31

LADO works, but its look at whether an agent CLI trusts the folder (`git rev-parse
--path-format=absolute`) needs git 2.31: with an older git LADO may not foresee a CLI's
"trust this folder?" question, or expect one that does not come. Install a newer git.

### Files of a worker's worktree are encrypted or LFS pointers

The session's start warned: `This repository's own git config names the filter "<name>"`.
LADO's own git runs no program the repository's git config names, since agents can write
that config; so a filter set only in the repository's `.git/config` (`git-crypt unlock`,
`git lfs install --local`) does not run when LADO checks out a worker's new worktree, and
those files stay as git stores them. A filter of your global git config runs. Move the
filter's lines, `[filter "<name>"]` and the keys under it, from `<repo>/.git/config` to your
global config (`git config --global --edit`); `git lfs install` (without `--local`) writes
LFS's there itself. Then start a new worker.

### `unable to read sha1 file` when a worker starts, in a partial clone

The repository was cloned with `--filter` (a partial clone), and the commit the worker
starts from has files whose content was never fetched. LADO's own git fetches nothing in a
session's repository, since the program that would fetch is named by the repository's git
config, which agents can write. Fetch the missing content yourself in the repository, e.g.
`git checkout` of that commit once, or work in a full clone (`git clone` without
`--filter`).

### `glab is not on the agents' PATH` or `glab … is older than 1.114.0`

Outside Docker LADO does not install GitLab's CLI: with a GitLab saved in Settings → Git
servers, the agents' git works, but they cannot open merge requests until you install glab
1.114.0 or newer (`brew install glab` on macOS; on Linux GitLab's packages from
https://gitlab.com/gitlab-org/cli/-/releases). Older glab sends no token from LADO, so LADO
does not sign it in. The start of each agent and `lado doctor` say so; the agents start all
the same. The same for `gh` with a GitHub server saved.

### `Agent CLI: no agent CLI installed`

No agent CLI is on the `PATH` of the terminal you ran `lado doctor` in, which is where it
looks. Install one ([Agent CLIs](#agent-clis)), open a new terminal and run `lado doctor`
again. LADO starts agents with the `PATH` of your login shell, so a CLI that works in one
terminal but not for LADO is usually added to `PATH` only in a file your login shell does
not read; `lado doctor`'s `Agent environment` line says where LADO's `PATH` comes from.

### Without uv

`pip install lado` (Python 3.10 or newer) installs LADO too, e.g. into a virtual
environment. `lado update` then only prints the commands to run by hand
([Installed otherwise](#installed-otherwise)).

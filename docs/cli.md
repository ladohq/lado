# The CLI in use

How the `lado` commands behave: starting, kits, logs, finishing, stopping, gates and the
rest. Moved from AGENTS.md's "Try it locally" (LAD-82).

Any command whose output's reader closes it early (`lado log s | head`, `lado ls | grep -q x`,
`lado --help | head -1`) ends quietly as a standard tool killed by SIGPIPE does: nothing on
stderr, no line in the error journal, exit 141 (128 + SIGPIPE, seen under `set -o pipefail`);
a command whose reader closes halfway through its work stops at that write. A broken pipe
that is not stdout's own (to a child process, a socket) stays an unexpected error, journaled
with its traceback (`cli.main`, LAD-394). LADO's internal commands (`lado mcp`, `lado hook`,
`lado loop`, `lado login-wait`) keep their own handling.

`uv run lado start <repo>` runs the working copy (a repository without commits is refused:
make a first commit). A new session is refused, exit 1, where nobody signs its agents'
commits by the commit author order (the project's, a git server's of a remote, LADO's, git's
own, the repository's config included): `nobody signs the agents' commits: LADO has no commit
author and git has no user.name or user.email` and the hint `Set the commit author in Settings
→ Git servers, or run: lado git-server author --name "Your Name" --email you@example.com`
(`runtime.NoAuthor`, for a folder, `--project`, a git URL and `--new` alike, and `POST
/api/sessions`). A resume by hand (`lado start` of a stopped session, `POST
/api/sessions/{name}/resume`) is refused the same way, before anything is stored or queued, and
the session stays stopped; LADO's own resume (below) is not. `lado start <git-url> [<folder>] [--branch NAME]` clones the URL's
branch (the remote's default without `--branch`) into the folder, a full path, by default
`<workspace>/<repo>` (the workspace: an absolute `LADO_REPOS`, else `~/workspace`, made with
the clone when missing), then starts there as `lado start <folder>` does: the folder must be new or
empty (a clone of the same repository there is refused with the `lado start <folder>` that
uses it as it is; LADO never fetches into or switches a folder that exists), and the new
session is checked whole before the clone (`runtime.check_new_session`: the kits and the
skills they expect, a name a session of another folder has, who signs its commits, the URL
counted as the clone's remote so its saved git server's author counts, the provider, which must be
given when it cannot be chosen, the permission mode, the kits' commands, the model and the
login), so a refusal clones nothing; a stopped session of that name and folder (the folder
gone) is not checked so, and the start resumes it in the clone, as for `--new`. git's
progress goes to stderr; Ctrl-C ends git's process group, removes the temporary folder and
exits 130 (`lado: clone cancelled`), a SIGTERM or SIGHUP the same way with 128 + its
number; a start refused after the clone says `the clone stays
in <folder>`. `<folder>` and `--branch` without a git URL exit 2. `--prompt TEXT` or
`--prompt-file FILE` (`-`: stdin; not both, exit 2) gives the supervisor a first message
from the human, for a folder, a git URL and a resume alike: read and checked
(`runtime.check_prompt`: not empty, at most `MAX_MESSAGE` characters; a file it cannot read
is exit 1) before any clone or start, stdin read once, and `first message: queued for the
supervisor` after the Started or Resumed line. The UI starts sessions too (Launch). Use `LADO_HOME=/tmp/some-dir` and
`LADO_TMUX_SOCKET=lado-dev` to keep test sessions apart from the LADO you work with.

A clone or listing git refuses says `cannot clone <url>: <reason> (<git's line>)` (`cannot
read …` for the listing) with a hint by its kind (`lado.clone.KINDS`, git's words under
`LC_ALL=C`). When the URL's host is a saved git server whose token git took (by host and port
for https, by host for `git@<host>:` and `ssh://git@<host>[:22]/`) and it refuses access, the
reason names the server, its host with its port: `<host[:port]> refused the token of the git
server <address>` (`Authentication failed`), `<host[:port]> refused access with the token of the
git server <address>` (git's `returned error: 403`), `no repository there, or the token of the
git server <address> cannot read it` (not found), with two lines, `Check the git server: lado
git-server check <address>` and `If its token expired or was revoked, replace it: lado
git-server add <address> --token`. An http(s) host that is not saved, github.com included, and
asks for a login (`<host> asks for a login`) or refuses access (`<host> refused access`) gets
`Add it as a git server with a token: lado git-server add <scheme>://<host>[:<port>] --token`;
its not found, ssh failures and the failures that are no access failure (unreachable, no
branch) keep their texts with no git server hint, and so does a host saved under another
scheme or port than the URL's, as git took no token from it. git's refusal of a server's
certificate (`SSL certificate problem` with OpenSSL, `server certificate verification failed`
or, from curl 8, `SSL certificate verification failed` with GnuTLS, and a certificate of another
host: `no alternative certificate subject name`, `does not match target host name`) is the kind
`cert_untrusted`, `the certificate of <host> is not trusted`: for a saved server's URL with
`Check the git server and trust its certificate: lado git-server check <address>`, for an
unsaved http(s) host with the hint to add it. LADO's container has no ssh:
there both ssh failures of a `git@<host>:` or `ssh://git@<host>[:22]/` address of a host no
server is saved for say `LADO's container has no ssh key for <host>` with `Add it as a git
server with a token: lado git-server add https://<host> --token`, and those of any other ssh
address `LADO's container has no ssh: clone by the repository's https address`, no hint;
outside it the ssh hints stay. A kit's, pack's or marketplace's
git failure carries the same hint on one line, its lines joined by `. `; the UI shows the git
server's way out as a link to Settings → Git servers (docs/design/ui.md).

github.com's token comes only from its git server, added by the human in Settings → Git
servers or with `lado git-server add github.com --token`. No start of LADO (`lado start`,
`lado ui`, `lado server`, the container's) and no launch of agents reads the GitHub login
outside LADO (`GH_TOKEN` or `GITHUB_TOKEN` of the login shell, the outside folder or LADO's
secrets, `gh auth token`) to save it: a new `LADO_HOME` has no github.com until the human
adds it. A github.com an earlier LADO (0.48.0 to 0.49) took over is kept as any saved server.

Agents and LADO's own git get no `GH_TOKEN`, `GITHUB_TOKEN`,
`GH_ENTERPRISE_TOKEN`, `GITHUB_ENTERPRISE_TOKEN`, `GH_HOST` or `GH_CONFIG_DIR` from the login
shell, the outside folder or a project: each agent's `gh` gets a config folder of its own with
no login (`GH_CONFIG_DIR=<its config folder>/gh`), `GH_TOKEN` of the github.com server, and
`GH_ENTERPRISE_TOKEN` of the GitHub Enterprise server its repository's `origin` is on (else of
the only one saved), with `GH_HOST` its host and port for the origin's server only. Nor do
they get `GITLAB_TOKEN`, `GITLAB_ACCESS_TOKEN`, `GITLAB_HOST`, `GITLAB_URI`, `GL_HOST`,
`GLAB_CONFIG_DIR`, `GITLAB_API_HOST` (it would send a saved server's requests, its token
too, to another host) or `GITLAB_REPO` (another project): each agent's `glab` gets a config
folder of its own with the saved GitLab
servers alone (`lado git-server`, below).

`lado start --new [<folder>]` (default: the current folder; relative paths are taken from
it) starts from scratch (`lado.scratch`): the folder must be new or empty (nothing but
`.DS_Store`) and in no git repository, and somebody must sign its commit: LADO's commit
author (`lado git-server author`), else git's `user.name` and `user.email`. It makes the folder (and the folders above it), `git init`, the branch
of `init.defaultBranch` (else `main`) and one empty commit `Start from scratch` (no file, no
signing, no hooks; LADO's author signs it, passed with `-c`, else git's own), prints `Made <folder> a git repository with an empty first commit`, and
starts the session as `lado start <folder>` does, named by `--name` or the folder. A refusal
is exit 1 with its hint and changes nothing: a folder with files gets LAD-5's `git init`
command, a folder of a repository `lado start <root>`, nobody to sign (`nobody signs the
agents' commits: LADO has no commit author and git has no user.name or user.email`) the hint
`Set the commit author in Settings → Git servers, or run:` with `lado git-server author --name
"Your Name" --email you@example.com`, in LADO's container too; then the new session is checked whole as before a clone, so a kit's refusal too
leaves the folder as it was; a git step that fails removes what it made. A start refused
after the repository was made (its window did not open, the name was taken meanwhile)
removes the folder it made, or the `.git` of an empty folder given, when it still holds
only that empty commit and no session has it, and says `removed <folder>, which this start
made`; otherwise it says `the repository stays in <folder>`. `--new` with a git URL, a second folder or
`--branch` exits 2. Without `--new`, `lado start` never makes a repository.

`lado project` keeps the human's projects (`lado.projects`, [design/projects.md](design/projects.md)):
a project is an id (lowercase Latin letters, digits and `-`, starting with a letter or
digit, at most 40 characters; it never changes), a title (the session title's rule; none
shows the id) and a record in lado.db; its folder is `<workspace>/projects/<id>`, derived
and made by LADO. `lado project create <id> [--title TEXT]` makes the record and the folder
(with the workspace and `projects/` when missing) and prints `Made project <id> "<title>":
<folder>`; it refuses, naming why and making nothing, a bad id, a taken id, an existing
`projects/<id>` (a dangling link too), a `projects/` that is the human's own folder (it
holds visible entries and none is a project's folder; `.DS_Store` and other names starting
with `.` do not count) and a workspace that is not a folder LADO may write in. `lado
project list` prints one line per project by id, columns padded: the id, the title (the id
without one) and the folder, `  (folder not found)` when it is missing (another workspace,
or deleted by hand); with none, `No projects. Make one with: lado project create <id>`.
`lado project show <id>` prints `<id> "<title>"`, `  folder:  <folder>`, `  made:    <local
YYYY-MM-DD HH:MM>`, `  author:  <name> <<email>>` (its commit author, `-` for none) and the project's
repositories read from the disk (`projects.repositories`:
the folders directly in the project folder, not hidden and not links, each a git root of its
own): `  repositories:` and one line each by name, `    <name>  <branch>  <remote>` padded,
`(detached)` and `(no remote)` for none, a symbolic link listed among them as `(a link to
<target>: clone it into <folder> instead)`; with none, `  repositories: none`; then the
project's variables: `  variables:` and `    <NAME>  <value>` by name, names padded, a line
break in a value shown as `\n` (`\r` as `\r`); with none, `  variables: none`; then the
names of its secrets, never a value: `  secrets:` and `    <NAME>` by name, or `  secrets:
none` (listed without opening a file: each file of its secrets folder that is no link, has a
variable name and is not reserved, also one readable by others, which a new value through
`--secret` writes 600; one the agents still cannot take is named by `lado doctor`). `lado project
set <id> NAME VALUE` sets a plain variable of the project (over its old value) that every
agent of the project's sessions gets from its next start ([design/agents.md](design/agents.md),
The agent's environment); a value starting with `-` goes after `--` (`lado project set shop
FLAGS -- -v`). It prints `Set <NAME> in project <id>.` and `Agents started from now on get
it.`, or, while sessions of the project run, `Agents started from now on get it; running
sessions of <id> keep the old environment until restarted: <names>`. It refuses, exit 1,
storing nothing: a name that is no variable name (`the name <NAME> is not a variable name:
Latin letters, digits and _, not starting with a digit`), a reserved one (the names the
login shell and tmux keep, any `LADO_*`, and the names LADO sets for the agent CLIs:
`<NAME> is reserved: LADO or the agent CLIs set it`), a name with `TOKEN`, `KEY`, `SECRET` or
`PASSWORD` in it in any case (`<NAME> looks like a secret (<word>): … set it as a secret
with lado project set <id> <NAME> --secret`), a name that is a secret of the project (`<NAME>
is a secret of <id>; remove it first with lado project unset <id> <NAME>`), and a value over
64 KiB of UTF-8 or with a NUL; `lado project set <id> NAME` with no value and no `--secret`
is exit 1 too. `lado project set <id> NAME --secret` sets a secret of the project, stored
in its own file `<LADO_HOME>/projects/<id>/secrets/NAME` (the folders 700, the file 600,
written beside its name and renamed over it, so a reader finds the old value or the new
one whole) and never shown again; every agent of the project's sessions gets it as it gets
a plain variable. On a terminal it asks `Value of <NAME> (not shown): ` and reads one line
without echo; otherwise it reads the whole of stdin, one line break at its end (`\n` or
`\r\n`) dropped (`printf '%s' "$KEY" | lado project set shop YOUGILE_API_KEY --secret`); the
agents get the value so read whole, its own line breaks kept (its file holds one more when
it ends in one, as the reader drops one, so such a value counts a byte more against 64
KiB). It
prints `Set secret <NAME> in project <id>.` and the agents' line above; for a GitHub variable
(`GH_TOKEN`, `GITHUB_TOKEN`, `GH_ENTERPRISE_TOKEN`, `GITHUB_ENTERPRISE_TOKEN`, `GH_HOST`,
`GH_CONFIG_DIR`, plain or secret), saved all the same, `<NAME> is not given to agents:
github.com and GitHub Enterprise take their token from Settings → Git servers.` instead, as
no agent gets one from a project; for a GitLab variable (`GITLAB_TOKEN`, `GITLAB_ACCESS_TOKEN`,
`GITLAB_HOST`, `GITLAB_URI`, `GL_HOST`, `GLAB_CONFIG_DIR`, `GITLAB_API_HOST`, `GITLAB_REPO`)
`<NAME> is not given to agents: a
GitLab takes its token from Settings → Git servers.` so. It refuses, exit 1,
storing nothing: a value on the command line, before it reads anything (`a secret's value
is never given on the command line (ps and the shell's history keep it); run lado project
set <id> <NAME> --secret and type it, or pipe it in`), an empty value, Ctrl-D at the prompt
too (`the secret <NAME> is empty; to remove it: lado project unset <id> <NAME>`), a name by the plain variables' name
rule above but for the secret's words (any other name may be a secret), a name that is a
plain variable of the project (`<NAME> is a plain variable of <id>; remove it first with
lado project unset <id> <NAME>`), a value over 64 KiB or with a NUL, an unknown project
(before it reads anything), and a symbolic link at `<LADO_HOME>/projects`, the project's
folder there, its `secrets` or the secret's file (`<path> is a symbolic link: LADO writes
and removes a project's secrets only in its own folders`); a write the disk refuses keeps
the old value (`could not write the secret <NAME> of <id>: <reason>`). No refusal holds the
value. A command line of `lado project set` that argparse refuses (a word it does not take,
so a value starting with `-` before `--`, plain or secret, an argument given to `--secret`,
`-h` or `--help` as `--secret=…`, a missing id or name) prints the command's usage and
`lado project set takes <id> <NAME>, a value and --secret, nothing more; a value starting
with - goes after -- (lado project set <id> <NAME> -- -v); a secret's value is never given
on the command line (ps and the shell's history keep it): run lado project set <id> <NAME>
--secret and type it, or pipe it in` on stderr, naming none of its words, exit 1, reading
and storing nothing; `-h` or `--help` alone prints its help. For it `lado`'s own `--help`
and `--version` take no abbreviation (`lado --vers` is an unrecognized argument): Python
3.10 matches them against every word, and `--=<value>` was refused as ambiguous, quoted.
`lado project unset <id> NAME` removes a plain variable or a secret with `Removed <NAME>
from project <id>.` and `Agents started from now on do not get it.`, or, while
sessions of the project run, `Agents started from now on do not get it; running sessions of
<id> keep the old environment until restarted: <names>`; a name the project lacks is exit 1
with `project <id> has no variable or secret <NAME>; its variables: <names>; its secrets:
<names>` (`none`), and a symbolic link on the way to a secret is refused as for `set`. `lado
project
rename <id> <title>` sets the title (`""` clears it); the id and the folder stay. `lado
project author <id> --name <name> --email <email>` sets the project's commit author, which
its agents commit as in every repository of it, over a git server's and LADO's (lado.db
alone; it goes with the project): `Agents of project <id> commit as <name> <<email>>.` and
the restart line; `--clear` removes it (`Project <id> has no commit author now: its agents
commit as LADO's or a git server's.` and the restart line); with neither it prints `<name>
<<email>>` or `Project <id> has no commit author: its agents commit as LADO's or a git
server's.`. Without the project's author, LADO judges each of its repositories (without
any, its folder) by the commit author order (lado.commit_authors.unsigned): where nobody
signs in any, the line is `Project <id> has no commit author now, and nobody else signs its
agents' commits: they cannot commit.` (the show without `now`); where in some only, `Project
<id> has no commit author now: its agents cannot commit in <repo>, <repo> (nobody signs
there).`; either is followed by `Set one: lado project author <id> --name "Your Name" --email
you@example.com, or LADO's in Settings → Git servers.`, and a clear then ends with `Running
agents keep the author they started with until they restart.` instead of the restart line,
exit 0. A git that cannot read its config is `git cannot read its config: <git's line>`,
exit 1, the clear kept. The checks and exits are `lado git-server author`'s (git 2.31 for a set, `… which
a project's commit author needs`); an unknown project is exit 1; setting or clearing it is the
human's alone, reading it an agent's too. `lado
project delete <id>` refuses, exit 1, changing nothing, while a session of the project, or
any session whose folder is inside the project folder (one started there before projects had
sessions; never through a project folder that is a link), is not stopped (`project <id> has
sessions not stopped: <names>; stop them first with lado stop <name>`); it prints the core's
preview, the one the UI shows: `Sessions to forget: <name> (<n> open run[s]), …` for the
project's stopped sessions and the stopped ones without a project in its folder (` (no
project)` after such one), then lists, under `Unpushed work in
<folder>:`, the folder itself when it is a repository's root (`the project's folder: …`,
first; the repositories in it are not its changes), each git repository directly in the
folder and each of its worktrees (one directly
in the folder once, under its repository) with uncommitted changes (untracked files too),
local branches with no upstream or ahead of it, as of the last fetch (LADO goes to no
network), `detached HEAD with <n> commit[s] on no branch` (commits no local or
remote-tracking branch holds) or `<n> stash[es]`, git's first line for a repository it
cannot read, and `the project's folder: could not check: <reason>` for a folder it cannot
list; `lado project repo remove` lists a repository's the same way. A project folder that
is a symbolic link lists nothing of its target. Without `--yes` it then refuses saying
what goes: `deleting project <id> removes its folder <folder> with everything in it`, for
a link `… removes the link <folder> only, not its target <target>`, for a folder not found
`… removes its record (its folder <folder> is not found)`, each followed by `[ and forgets
its <n> session[s]]; run again with --yes`. With `--yes` it removes the
folder whole, then forgets the project's sessions as `lado forget --force` does, then its
data folder `<LADO_HOME>/projects/<id>/` with its secrets, then the record (`Deleted project
<id>`): a folder that is a symbolic link loses the link only, nothing outside
`<workspace>/projects/` is removed, links inside are removed as links, a folder not removed
whole keeps the sessions and the record, and a session or a data folder not removed keeps
the record (run it again). A symbolic link on the way to the data folder or in it refuses
before anything is removed, naming the link. `lado project create` refuses an id whose data
folder `<LADO_HOME>/projects/<id>` is left from a failed deletion (`<path> is left from a
project <id>: remove it or choose another id`): a new project never inherits its secrets. A stopped session from before projects had sessions,
in the project's real folder, is forgotten with it; nothing in a link's target is. An
unknown id is exit 1 with `unknown project "<id>"`, also for a project deleted while `lado
project set` writes (no row and no secret file of it are kept). `create`, `rename`, `delete`, `set`, `unset`, `repo add` and `repo remove` are the
human's: inside an agent of LADO (`LADO_AGENT` set) they exit 1 with `lado project <command>
is for the human; agent "<agent>" cannot use it` (`set --secret` before it reads stdin),
while `list` and `show` work; no MCP tool changes projects, their repositories, their
variables or their secrets. `lado project` and `lado project repo` alone print their
help.

`lado project repo add <id> <git-url> [--name NAME] [--branch BRANCH]` clones the URL (its
default branch, or `BRANCH`) into `<workspace>/projects/<id>/<name>`, `<name>` being `NAME`
or the URL's repository name, as `lado start <git-url>` clones: `Cloning <which> of <url>
into <folder>` and git's progress on stderr, a hidden temporary folder beside the target
renamed only once git succeeded, Ctrl-C `lado: clone cancelled` (exit 130) and SIGTERM or
SIGHUP `lado: clone cancelled (<signal>)` (exit 128+n), leaving neither folder. `lado
project repo add <id> --new <name>` makes the folder a repository with one empty commit, as
`lado start --new` does (the author checked first: the project's, else LADO's, else git's
own, which signs its commit), and prints `Made <folder> a git
repository with an empty first commit`. Both then print `Added repository <name> to project
<id>: <folder>` and `Start a session in it: lado start --project <id> --repo <name>`. A
repository's name is 1 to 100 Latin letters, digits, `.`, `_` and `-`, not starting with `.`
or `-`, its case kept (`the repository name <name> is not valid: …`); a name any entry of
the project folder has is refused (`<folder> already exists in project <id>: choose another
name with --name`), as are an unknown project, a project whose folder is not found (`the
folder of project <id> is not found: <folder>`) and a URL that names no repository: exit 1,
nothing cloned or made. A URL with `--new`, neither, `--name` or `--branch` with `--new`,
and a source that is no git URL (a local path: give it as `file://<path>`) exit 2. An
empty `--name` is a name too, refused by the rule.

Both `repo add` and `repo remove` work only in the project's own folder: one that is a
symbolic link (to another project's folder, or anywhere), or whose real path is not
`<real projects/>/<id>`, is refused, exit 1, with `<folder> is a link or not where project
<id>'s folder belongs: LADO adds and removes repositories only in the project's own
folder`, nothing added or removed.

`lado project repo remove <id> <name> [--yes]` removes an entry of the project folder that
is a repository or a symbolic link. It refuses, exit 1, changing nothing, while any session
whose folder is inside the repository (one without a project too) is not stopped
(`repository <name> of project <id> has sessions not stopped: <names>; stop them first with
lado stop <name>`), an unknown project, a name no visible entry has (`project <id> has no
repository <name>; its repositories: <names>`, or the `no repositories yet` text), and an
entry that is neither (`<name> in project <id> is not a repository: LADO removes only
repositories and links`). It prints `Sessions to forget: …` for the stopped sessions in the
repository of the project and of none (from before projects, by their folder, each marked
` (no project)`; a session of another project never) and `Unpushed work in <folder>:` with
the repository's lines as `lado project delete` gives them, its workers' worktrees
included; without `--yes` it then
refuses (`removing repository <name> of project <id> deletes its folder <folder> with
everything in it[ and forgets its <n> session[s]]; run again with --yes`, or for a link
`removing <name> of project <id> deletes the link only, not its target <target>; run again
with --yes`). With `--yes` it removes the folder whole (links inside as links; refused when
its real path is not directly in the project folder's), then forgets those sessions as `lado forget --force` does, and prints
`Removed repository <name> from project <id>`; a link loses the link only (`Removed the
link <name> from project <id>`). A folder not removed whole keeps the sessions; a session not
forgotten is named with `lado forget <s> --force`. The project's record, its other entries
and sessions stay.

`lado start --project <id> --repo <name>` starts a session in the project's repository
`<name>` (one `lado project show` lists), named `<id>-<name>` without `--name`, said once
when one repeats the other (`lado`/`lado` is `lado`, `lado`/`lado-site` is `lado-site`,
`acme-web`/`web` is `acme-web`; a session named `lado-lado` before is resumed by `--name
lado-lado`), and prints
`Started session "<session>" in <folder> (project <id>)`; the session refers to the project
in lado.db (`sessions.project`) and keeps it for good: a resume keeps it, a session its
supervisor starts with `start_session` is in the same project and repository, and a name a
session of another project or of none has is refused (`session "<s>" is in project <p>` or
`is not in a project`, `; a session's project never changes: give another name with
--name`). Its other options work as for a folder. An unknown project (`unknown project
"<id>"`), a name that is no repository (`project <id> has no repository <name>; its
repositories: <names>`, or `has no repositories yet: add one with lado project repo add <id>
<git-url> or --new <name>`) and a link (`<name> in project <id> is a link to <target>: clone it into <folder>
instead`) are exit 1. `--project` without `--repo`, `--repo` without `--project`, and
`--project` with a folder, a git URL, `--new`, `--branch` or a second folder exit 2.
While `<workspace>/projects/` is LADO's (a project's folder is in it), no new session
without a project starts inside it, by its real path, on any way: `lado start <folder>`
(a folder without git too), a clone, `--new`, the UI's folder, clone and fresh start, and
`start_session` from a session without a project. The refusal is exit 1 with the project
and its command: `<path> belongs to the project <title>: start a session in the project`
and `Start a session in the project: lado start --project <id> --repo <name>` when the path
is in the project's repository `<name>`; a clone or fresh start (the UI's folder check too)
aimed at a new folder `<workspace>/projects/<id>/<name>` with a good name gets `Add a
repository to the project: lado project repo add <id> <url>[ --name <name>]` or `… --new
<name>`; anything else, the project folder itself too, gets `See the project's
repositories: lado project show <id>`. For a
folder of no project, `<path> is in <workspace>/projects, which holds LADO's projects only:
start a session in a project, or move the folder out of projects/` with `See the projects:
lado project list`. A resume is never refused by it: a session started there before
projects had sessions keeps no project and resumes. `lado ls` prints `  project <id>` after
a session's folder.

`lado doctor` never migrates or writes lado.db (`cli.NOT_MIGRATING`). When lado.db is not at
this LADO's schema, a `lado.db` line follows the `LADO` line; at this schema, or with no
lado.db, there is none. Older with no session running: `info`, `schema <n>, this LADO knows
<m>: lado ls or lado start upgrades it (its backup goes to backups/)`. Older with sessions
running in tmux (those that keep `lado ls` from migrating, `runtime.migration_due`): a
warning, `schema <n>, this LADO knows <m>, and the sessions "<a>", … run on it`, with
`stop them with lado stop --all (it upgrades lado.db), then lado start`; when tmux cannot
run, a warning `schema <n>, this LADO knows <m>; the sessions running on it not checked:
<tmux's error>`, and the rest of the report follows. Newer: a warning
with the newer-LADO refusal's words; incompatible: `FAIL` with that refusal's words, and the
doctor exits 1. The checks that read lado.db (`Projects`, `Artifacts`, `Agent config
folders`, `Model servers`) then say `not checked: lado.db is not at this LADO's schema (see
lado.db)`.

LADO's folder (`LADO_HOME`, `~/.lado`) is closed to other users of the machine: a new one is
made with mode 700, and `lado start` (every form) and `lado server` (so `lado ui` and LADO's
image) close an open one the user owns to 700 first, silently; a chmod that fails goes to
the error journal and the start goes on. LADO makes `lado.db` (and so its `-wal` and `-shm`),
`server.json` and its lock files there 600; files already there keep their mode, and no
LADO process changes its umask, so the agents, tmux and git keep the user's. `lado doctor`
reads only: after the `LADO` line (and the `lado.db` line) a `LADO's folder` line, `ok` with
`<path>, closed to other users` when its group and others have no permission (`<path>, not
made yet: LADO makes it closed to others` when there is none: doctor makes none); for the
user's own open folder `warn` with `<path> is open to other users (mode 755)` and `close
it: chmod 700 <path> (lado start does it too)`; for another user's open folder, which LADO
leaves as it is, `warn` with `<path> belongs to <owner>, not to you: …` and `make it yours
and close it: sudo chown <user> <path> && chmod 700 <path>, or set LADO_HOME to a folder of
your own`.

When model servers are saved (`lado model-server add`), `lado doctor` prints one `Model
servers` line: all of them probed at once with their kept keys, so it takes one probe's
time (about 10 s at most for a server that hangs). `ok` names each with its type
(`LM Studio at home lists its models (LM Studio)`: the probe reads the list and sends no chat, so a
server that fails a chat still reads `ok`); `warn` names each that does not answer, asks for
a key, refuses its key or is no server LADO knows, with the probe's reason, each configured
model on a server that answered with a list lacking its model (`model "<name>" (<model>) is
not in <server>'s list of models`; never removed for it), each key file
that is not a regular file, cannot be read or has a mode other than 600, and each folder of
`<LADO_HOME>/model-servers/` of no saved server, as left over (also when none is saved). It
never fails: doctor's exit status is as without it.

With a default model set (`lado model default`), `lado doctor` prints one `Default models` line
after it, from the same probes, asking no server again: `ok` names each default; `warn` names each
that cannot start (`OpenCode's default Локальная Qwen: LM Studio дома does not answer (…)`, with
the reason of the server's probe, `…: qwen3-8b is not in LM Studio дома's list of models`, `Codex
CLI's default gpt-5.4-old: its list no longer has it`), or that it cannot check as the agents'
environment cannot be read. It never fails either.

With git servers saved (`lado git-server add`), `lado doctor` prints a line per server after
`git author`, named `git server <address>`, by the check of `lado git-server check`: `ok` with
its `Works: …` line (`warn` for a GitLab token without `api`, with `replace it with a token
with the scope api: lado git-server add <address> --token`), `warn` with its line and hint
otherwise (`GitHub refused the token: it
expired or was revoked` with `replace it: lado git-server add <address> --token`; `<host> does
not answer: …` with the reach hint; a certificate not trusted or changed with its line and
`trust it: lado git-server check <address>, or Check in Settings → Git servers`, never trusting
it itself; one trust cannot fix with the check's hint). A GitHub server with a certificate
gets after its line `[info] gh: does not get the certificate of <address>: agents' gh cannot
reach it; git can`. A missing token file (no request sent) and a saved
address this LADO no longer takes (`its saved address is not taken any more (…)`, `remove it:
lado git-server remove <address>`) are warnings too. The servers are asked at once, while the
model servers are probed, so doctor waits about one check's time (about 10 s at most). It never
fails, and saves no login: a server saved with `--kind` that works stays `not checked` in `lado
git-server list` until `lado git-server check` or Settings' Check. With no server saved there is
no line; with lado.db at another schema, one `[info] git servers: not checked: lado.db is not
at this LADO's schema (see lado.db)`; with lado.db locked by another process for longer than
its 10-second wait, one `[warn] git servers: not checked: lado.db is busy` for these and the
GitHub lines below, and the other checks follow.

Then one line per tool of the saved servers' kinds, named by the tool, on the agents' PATH as
a launch finds it: `[ok  ] glab: glab 1.130.0 (206ebab4f)` (its `--version` line), `[warn]
glab: not on the agents' PATH: agents cannot open merge requests on <addresses>` with `install
glab 1.114.0 or newer`, `[warn] glab: glab 1.80.0 is older than 1.114.0, which LADO needs to
sign it in` with `update glab`; the same for `gh` with a GitHub server saved. None fails.

After them come the lines of the GitHub login outside LADO, never a value: `[warn] GitHub
login outside LADO: <names> set but not used: github.com takes its token from Settings → Git
servers` naming each GitHub token or host variable of the outside folder (`GH_TOKEN in
<folder>`), the login shell (`GH_TOKEN of your shell`) or a project (`GH_TOKEN of project
<id>`), and `[info] GitHub login outside LADO: the GitHub CLI's own login is not used by
agents` while `gh auth token` finds a login of its own in the agents' environment, with `: add
github.com in Settings → Git servers` while github.com is not saved (not while lado.db is of
another schema, before its migration or after going back). Neither changes the exit
status. GitLab's the
same way: `[warn] GitLab login outside LADO: GITLAB_TOKEN of your shell set but not used: a
GitLab takes its token from Settings → Git servers` for each GitLab variable no agent gets;
`[warn] GitLab login outside LADO: OAUTH_TOKEN of your shell reaches agents: their glab sends
it to a GitLab not in Settings → Git servers (gitlab.com by default)` with `remove it from the
agents' environment unless another tool needs it` for an `OAUTH_TOKEN` agents keep (other
tools read it too), and
`[info] GitLab login outside LADO: the GitLab CLI's own login is not used by agents` while the
human's glab configuration (its `GLAB_CONFIG_DIR`, else `$XDG_CONFIG_HOME/glab-cli` or
`~/.config/glab-cli`) holds a token or `use_keyring: true`, read as text: no glab is run.

`lado doctor` prints a login line after each installed agent CLI's version, read by the CLI's
own status command in the environment its agents get without a project, the login taken
whole from one layer (`claude auth status --json`, `codex login status -c
cli_auth_credentials_store="file"`, `opencode auth list`, `kilo auth list`; Codex's
`OPENAI_API_KEY`, which LADO hands its agents, without the command): `[ok] <CLI> login:
<how> · <where from>`, where from the layer that gives it (`LADO's secret`, `outside
folder`, `login shell`, `the process that starts LADO`) or the CLI's own login file
(`Claude Code's login file`, `Codex's login file`, or the file's path), e.g.
`[ok] Claude Code login: Subscription (token) · LADO's secret`; `[warn] Claude Code login: not logged in: only
its agents on your model server's models start; log in in Settings → Agent CLIs for its own
models` for a CLI whose agents need one (Claude Code; Codex on OpenAI's models, its
default, by the model provider of the user's Codex config); `[warn] Codex CLI login: not
logged in: Your Codex keeps its login in the system keyring, which Codex agents cannot
read. …` when the user's Codex is logged in only there;
`[info] <CLI> login: none` for the others; `[warn] <CLI> login: unknown: <why>` when the
command fails, times out (10 s) or prints what LADO cannot read. None of them changes the exit
code. LADO's secrets (the login variables set in Settings, `<LADO_HOME>/secrets/`) get a line
after `Variables from outside` only when one takes the place of the outside folder's (`[info]
LADO secrets: <NAME>[, …] overrides LADO_ENV_DIR`) or a file there is not used (a warning, by
name with why, never a value).

A new session without `--provider` takes, in order: the provider of its folder's last
session if installed on the agents' PATH, else that of the latest started session of any
folder if installed, else the only one installed; it prints the choice with its reason
(`provider: claude (the folder's last session)`, `(your last session)`, `(the only one
installed)`). With none of these it is refused: `which agent CLI should the session run?
Installed on the agents' PATH: …; give one with --provider NAME`. The UI's New session
window suggests its agent by the same rule.

A new session of a CLI that needs a login and has none, read in the environment its agents
would get (with the project's secrets for `--project`), is refused with exit 1 before
anything is stored: `lado: Claude Code is not logged in, so the session was not started: log
in in LADO's UI (Settings → Agent CLIs, `lado ui`), or set
CLAUDE_CODE_OAUTH_TOKEN as LADO's secret or a project secret` (Codex: `lado: Codex CLI is
not logged in, so the session was not started: … or set OPENAI_API_KEY as LADO's secret or
a project secret`). `lado start <git-url>` and
`lado start --new` say so before the clone or the new folder (`runtime.check_new_session`). A supervisor's `spawn_worker` of such a CLI gets
`… so the worker was not started: ask the human to log in in Settings → Agent CLIs and
environment, or start the worker with another provider`; each worker is checked by its own
provider, so a Claude session's supervisor can still start Kilo workers. A resume by hand
(`lado start` of a stopped session) is refused the same way by the provider of the
supervisor it starts: `lado: Claude Code is not logged in, so the session was not resumed:
…`, the session stays stopped; `--provider kilo` resumes it with a Kilo supervisor. LADO's
own resume is not refused (at the container's start, and `lado update`'s, which runs
`lado start --wait-for-login`, a flag for LADO, not listed in `--help`): its Claude agent
waits, and `lado ls` prints under it `waiting: Claude Code is not
logged in: log in in Settings → Agent CLIs, or set CLAUDE_CODE_OAUTH_TOKEN;
the agent starts by itself once you do`; it starts by itself once there is one. Nor is
it refused where nobody signs its agents' commits (or git cannot read its config): the
session resumes, its output (`lado: …` on stderr, the container's `lado: session "<s>": …`
line, and loop.log) has `nobody signs the agents' commits: LADO has no commit author and git
has no user.name or user.email; the session resumed, but its agents cannot commit: set the
commit author in Settings → Git servers, or run: lado git-server author --name "Your Name"
--email you@example.com, then stop and resume the session`, and the supervisor gets LADO's
message `nobody signs the agents' commits` with that text before the human's first message,
to tell the human in the chat. A login
that cannot be read refuses nothing and holds no agent: `lado start` warns `cannot tell
whether Claude Code is logged in: <why>; the agent starts all the same`.
`lado start --model <name>` starts the session's agents of its provider's CLI on a model, the
name read as `lado model default` reads it: a saved model of that CLI (`lado model list`, ignoring
case) or a built-in one; taken without the spaces around it. A saved model of another CLI is
refused (`"Локальная Qwen" is a model of OpenCode, not of Claude Code`): the model never changes
the session's CLI. `--model ''` (or only spaces) is the CLI's own settings, past any default, and a
resume keeps it. A session with no `--model` keeps no choice: it starts on its CLI's default model
as it is at each launch, else as the CLI chooses; a resume on another default prints `changed
model: Локальная Qwen -> Рабочая Qwen`, also among the start's warnings in loop.log.
The model goes to the CLI its own way:
Claude Code with `--model`, Codex with `model` in its agent's config.toml (the carried
profile's too, as that wins), OpenCode and Kilo with `model` in their config content and with
`--model`, which alone beats Kilo's remembered `/model` pick; never
the user's own config. A session's model is where an agent starts, not a limit: every model saved
for OpenCode or Kilo CLI goes into each of their agents' config, one provider per server
(`lado-<server id>`, shown as `LADO · <server>` in `/model`), beside their built-in ones, whatever
the session chose; each server's key reaches the agent only as a variable of its launch. A server
whose key file cannot be read, or whose key holds `"`, `\` or a control character, which those CLIs
put into their config as it is, is left out with a warning; an agent that starts on it is refused. Each key sent
over plain http to an address outside the machine and network is warned about, and the session
starts.

A model on a server is checked by the probe of `lado model add`, within its timeout, before a
start and each resume, whether given, kept or a default: a server that does not answer, or a list
that lacks the model, is refused with exit 1 before anything is stored (`lado:
http://localhost:1234 does not answer (connection refused); LADO cannot check qwen3-8b`). A silent
server of another saved model stops nothing. A model on a server of a type its CLI cannot use
is refused with no request (`Локальная GPT is on the model server LM Studio дома; LM Studio дома
does not suit Codex CLI: its Responses API loses Codex CLI's MCP tools, so the agent could not talk
to LADO; Kilo CLI and OpenCode do`). A model whose id its CLI reads as its own
(Claude Code's `sonnet` or `default` in any case, a name ending in `[1m]`) is refused with no request, when saved too
(`Claude Code reads sonnet as its own model, so it would not ask Шлюз for it; give the model another
name on the server`). A Claude Code or Codex model on a server needs no login of its CLI, at a start, a resume, a
worker and before a clone (`lado start <git-url> --model`). A spawned worker's model is checked in the same way,
given or not, and a refusal leaves no worker; one not given adds `list_models shows the others,
model="" is the CLI's own settings`. A
refused default adds `it is OpenCode's default model: start with --model '' for its settings, or
change it with lado model default opencode`.

A built-in model is checked first (`lado.model_check`) against the CLI's
own, local list: an alias of the CLI (Claude Code's `opus`, `sonnet`, …) or a name of the
list starts; a name the list lacks is refused with exit 1 before anything is stored (`lado:
gpt-9 is not in Codex CLI's list of models; codex debug models prints the list`); a CLI
that gives no list (Claude Code beyond its aliases, Codex on a model provider other than
OpenAI's, a list command that fails or runs over 15 s) starts with a warning on stderr,
also in loop.log (`lado: Claude Code gives no list of models beyond its aliases: LADO cannot
check claude-opus-5-5; a wrong name stops its agents at their first turn`). The lists:
`codex debug models --bundled` and the account's catalogue Codex cached in its home,
`opencode models`, `kilo models`; LADO asks no model API. The session keeps it (`lado.db`,
`sessions.power`, a saved model by its id, so a rename applies): a resume without `--model` keeps
it, `--model ''` goes to the CLI's settings, a resume with another `--provider` and no `--model`
drops it; each prints `changed model: codex gpt-5.6-sol -> Codex CLI's settings` (`-> CLI default`
for a dropped one, the name of the default it goes to, or one model to another). A
resume checks the model it keeps as a given one: one its CLI's list no longer has is
refused before anything starts, the session stays stopped with its model, and the refusal
names the way out (`lado: gpt-5.4-old is not in Codex CLI's list of models; codex debug
models prints the list; the session ran on it before: resume it with --model '' for Codex
CLI's settings or --model <model> for another`); a saved model since removed reads `the session ran
on the model Рабочая Qwen, which is no longer saved; resume it with …`, and a stored table that
cannot be read `the session's model cannot be read; resume it with …`, while `lado ls` and the UI
list that session as any. LADO's own resumes (the container's
start, `lado update`) leave it stopped and log the refusal. A
worker spawned with another provider and no `model` starts on its own CLI's default model, else as
that CLI chooses, and then `spawn_worker` warns
`w1 runs on Claude Code's default model: the session's model gpt-5.6-sol is for Codex CLI`. A
supervisor sees what can run with `list_models` and names it in `spawn_worker(model=…)`: the name
picks the worker's CLI, the session's first, then the only other that has it; a name of several is
refused, naming them. A name outside the lists of a CLI with no full list needs an explicit
`provider`, and then starts with a warning.
`lado ls` and `list_agents` show each agent's model, a model of a server by its saved name.

There is no `lado login`: in a terminal the CLIs' own commands log in. Every Codex agent
shares the login of the user's own Codex (`codex login`, `codex login --device-auth`).

`lado doctor` always has a `Workspace` line: `<path> (LADO_REPOS)` or `<path> (default)`, `info`
with `, not made yet: the first clone or project makes it` while the folder is missing, and a
warning for a `LADO_REPOS` that is not absolute (ignored: `LADO uses <home>/workspace`), a path
that is not a folder, one LADO may not look at, or a folder it may not write in. Once LADO has
a project or `projects/` exists, a `Projects` line follows: `<n> in <workspace>/projects`, or a
warning naming projects whose folder is not found, foreign entries of `projects/` (no project's
folder) and a `projects/` that is the human's own folder. While a project's variable or
secret its agents get has the name of a variable the outside folder (`LADO_ENV_DIR`) gives, an `info` line
after `Variables from outside` names it: `Project variables: <id> overrides <NAME>[, …] of
LADO_ENV_DIR`, the projects by id joined by `; `, never a value; with no such name, or no
lado.db, there is no such line. When a file of a project's secrets folder is not given to
its agents, or the folder itself is not used, a warning follows: `Project secrets: <id>:
<name> not used: <reason>[; …]` (`<id>: secrets folder not used: …` for the folder), by
project and file name, never a value; the reasons are the outside folder's, and `a symbolic
link` and `readable or writable by others: chmod 600 it` (`chmod 700 it` for the folder),
as only LADO writes that folder. With every file usable there is no such line, and the
warning leaves the exit code 0.

`lado kits add <git-url>[@vX.Y.Z]` installs the kit of a repository (a row in lado.db; its
clone in the git cache): without a tag its latest release, with `--pre` its latest version
of all. A folder (read in place, the way to develop a kit) has no version. `lado kits add <kit>[@vX.Y.Z]
-m <marketplace>` takes the kit's address from that marketplace's list; without `-m` LADO
never looks in a marketplace. A kit not from the official marketplace or a folder shows
what would be installed (address, version, commit, MCP servers) and asks `Install? [y/N]`;
`--yes` skips the question, and without a terminal it is required. A kit whose latest
version needs a newer LADO is refused. `lado kits update <name> [vX.Y.Z]` moves a kit
installed from git to its latest or another version without asking, and warns on stderr
about the MCP servers the installed version did not start: running sessions build their
kits again at each spawn and run start, so only their new agents get it (the output says
so and names the running sessions that use it, `kits.update_line`); the old clone stays
in the cache. `lado kits outdated` checks each installed kit
against its remote's tags and says why it does not check a folder or a kit whose folder is
missing. `lado kits check <folder> --tag vX.Y.Z`
(a kit's CI) gives the verdict add would give for that tag without installing
(`kits.load_release`, shared with add), and fails on `kits.lint`'s problems (hardcoded
paths, the graph rules of `flows.lint`); `kits.warnings` are printed as `warning:` and do
not fail it (a flow step's role not in the kit, a role that acts in none of the kit's
flows, a version that differs from the clone's tags). A tag that points to another commit
than the installed one is a loud warning (outdated, update, add). `lado kits remove <name>`
drops the row; its folder stays (one already gone is no error); it warns on stderr about
the running and stopped sessions that use the kit (`runtime.kit_users`, the lines the UI
shows too). `lado kits` lists every kit
with its version and where it comes from (the marketplace it was added from, `removed` when
that marketplace is gone), and on stderr what to do with an older LADO's `LADO_HOME/kits`;
`lado kits show` names each kit's packs and where each agent's skills come from.
`lado marketplaces [list]`, `add <name> <git-url>`, `remove <name>`, `enable|disable
<name>` and `update [<name>]` manage the marketplaces; `official`
(github.com/ladohq/marketplace) is always there and can only be disabled. `remove` names
the installed kits from it, which stay. The UI's Kits page does all of this too.

`lado log <session>` shows what happened in a session: messages between agents (one line
with their delivery state and summary, the body indented below) and agent events (spawned,
status changes; in `server` mode, the default, `server_unreachable` once per agent and
outage: "LADO server could not be reached from <agent>: its hooks tried for <n> s, <w> of
its events waited in its queue", and how many were lost when its queue was full; `<n>` is
how long its hooks tried, not how long the server was down. A server that answered a hook
late, or was starting, gives none, unless the events waited over a minute; `hooks.log`
keeps the hook's line; `hooks_refused` once per launch
whose hooks LADO refuses: "LADO refuses <agent>'s hooks: <reason>. Its messages are not
delivered; restart the session: lado stop, then lado start", its messages failed).
`--agent NAME` keeps one agent's lines, `-n N` the last N entries, `--follow` keeps printing new ones until Ctrl-C.
With `--follow` a message is printed once, with the state it had then; a later delivery
is not printed again. Without it a message's `[state]` is the state it has now, beside
the time it was created: `[read]` means its body was returned by `read_messages` at some
time after that, not at the time shown.

`lado finish <session> <agent>` ends a worker whose branch is merged into the session repo's
current branch: it removes the worktree and branch, drops the agent from `lado ls` (its
messages and events stay in `lado log`, with a `finished` event), then closes the window (a
window already gone is fine, as for a worker that ended by itself; one that does not close
is an error that says the worker is finished and gives the `tmux kill-window` for it).
Messages it never got and bodies it never read are dropped, so a later worker of the same
name starts fresh. It refuses an unmerged branch or uncommitted changes; `--discard` ends
the worker anyway and throws that work away. "Merged" is LADO's own check against the
repo's current branch, the one gate: the branch then goes with `git branch -D`, as `-d`
would check a pushed branch against its upstream instead (`runtime.remove_work`, also a
run's end). A worktree or branch already gone (deleted by hand, an end that stopped half
way; `runtime.gone`) is no reason to refuse: the finish removes what is left and says
what was gone (`work_state`'s `gone`, the UI's Agents tab). With the branch gone, the work
is the worktree's HEAD (`runtime.tip`): commits there not in the current branch, or
uncommitted changes, are still refused without `--discard`. The supervisor does the same
with the MCP tool `finish_worker`. A worker of a flow run only has its window closed while
the run is open: the worktree and branch belong to the run; the run's end removes them by
the same rules, so a gone worktree or branch never keeps it from closing its workers. A
finish of a worker whose finish still runs elsewhere (the supervisor's `finish_worker`, the
UI's Finish, another `lado finish`) is refused with `finish_worker of <worker> is still
running; check list_agents`, and changes nothing; a finish whose process was killed blocks
nothing.

`lado stop <session>` marks the session stopped, kills its tmux windows, then closes the
UI's terminals of its agents (their viewer sessions). A kill that fails leaves it marked
stopped: the error says its agents may still run and gives `tmux -L <socket> kill-session -t
<session>`, after which `lado start` resumes it (`lado stop` refuses a stopped session). Its history,
runs and gates stay, and so do worktrees and branches. Its agents are forgotten (their names
are free again; `lado log` keeps what they did), and messages they never got or whose body
they never read are dropped, with the count in the output: new agents start fresh. Its
open questions to the human are closed, also with their count (`; 1 open question closed`).
It returns only after the session's loop (the server's thread; `lado loop` in `inprocess` mode) has ended, which it does at its next
pass, so neither the loop nor the agents' hooks write into `LADO_HOME` afterwards (LADO does
not make a home deleted right after again, and `lado stop s && lado start s` leaves one loop, the new one); a loop
that has not ended within three intervals plus the database's lock wait (about 16 s; the stop
returns as soon as the loop ends, so a loop a busy machine holds back for a few seconds is
waited out) leaves the session stopped and fails the
stop (exit 1) with `session "<s>" is stopped, but its loop did not end
(LADO_HOME/loop/<s>.lock is held); see <LADO_HOME>/loop.log`. The UI's Stop waits the same way.
`lado stop --all` stops every session not stopped yet (also one whose tmux or loop is gone),
prints each as soon as it is stopped, then waits for all their loops at once, within one such
wait for them all. `lado stop` and
`lado stop --all` look for each session's tmux, and kill it, on the tmux socket the session
recorded at its start, whatever the shell's `LADO_TMUX_SOCKET`; a socket not the shell's is
named: `Stopped session "pay" (tmux socket lado-dev).` A session started before LADO recorded
its socket is looked for on the shell's socket, and `lado stop --all` says so first, once:
`Sessions started before LADO recorded their tmux socket are looked for on tmux socket "lado"
only.` `lado attach`, `lado start` and `lado update` look on the recorded socket too:
`lado attach pay` attaches there and brings back the session's passes there; `lado start` of
a session running there is refused as on the shell's own socket, with the socket named
(`session "pay" is already running (tmux socket lado-dev); use \`lado attach pay\``), and
nothing is marked stopped or started; `lado update` and its rollback resume each session on
its socket (a session that recorded none on the updater's), and each resume command it
prints, and the UI's update plan shows, starts with `LADO_TMUX_SOCKET=lado-dev ` when that
socket is not the shell's. They resume each session in the Agent API mode it recorded too
(`inprocess` for one that recorded none), whatever the updater's own, from a shell or the
UI alike, the UI server first when any of them recorded `server`; a resume command names
`LADO_AGENT_API=<mode> ` (after the socket) when that mode is not the one a start of the
printing process takes (`server` when the shell sets none): `LADO_AGENT_API=inprocess lado
start <repo> --name pay`. An update to a release before `server` became the default (before
0.52.0rc1, such as `lado update 0.51.0`) gives back that release's behaviour instead: every
session resumes in the updater's own `LADO_AGENT_API`, else `inprocess`, its plan says so
(`The sessions resume in inprocess mode: LADO 0.51.0 runs its agents so unless
LADO_AGENT_API says otherwise.`), and its resume commands name no mode, as they run on that
release from the same shell. The UI server an update starts runs in the updater's own
environment, by the default of the release it starts on: from 0.52.0rc1 on `server` mode
unless it sets `inprocess`, before it `inprocess` unless it sets `server`. A resume by hand of a stopped session (`lado start`) runs on the
shell's socket. In `lado stop --all` a session it cannot stop, or whose loop does not end,
does not keep the others running, and the error names it and the ones stopped (exit 1). On an older `lado.db` (a LADO upgraded by hand) this
LADO cannot mark a session stopped without migrating: `lado stop <session>` is refused,
with nothing changed, while another session runs, and points to `lado stop --all`;
otherwise the stop kills the tmux sessions, waits for their loops (one that does not end
stops it before the migration: run it again), migrates, then marks them stopped.
`lado ls` shows the session as `(stopped)` with its open runs and gates; `lado log` works
as before. `lado start` with the same name resumes it (also when
its tmux server died without `lado stop`): the repo must be the same, and `--kit`,
`--without`, `--provider` and `--permission-mode`, when given, replace the stored ones
(the output says what changed). `--permission-mode` takes a provider's other name of one of
its modes as that mode, at a start and a resume, stored so too: Claude Code's `manual` is
`default` (as Claude Code itself takes it), so a session stored with `manual` resumes as
`default`; `lado start --help` lists only the modes. The new supervisor starts with one message from `lado`,
`session resumed: <n> open runs`, whose body says per open run what waits: the human at a
gate (answer with `lado answer`), the supervisor's own step (its step message follows), or a
worker to start with `spawn_worker(run=...)`. Such a worker opens in the run's worktree on
its branch, made again from the branch if the folder is gone. When a stop closed questions
to the human no supervisor was told of, a second message from `lado` lists them, to ask
again what is still needed. An open run that needs a role
the resumed session lacks is reported on stderr and in that body; `flow_cancel` or
`lado flow-set` move it on. While a session is stopped, nothing starts or moves in it:
`lado answer`, `lado flow-set`, spawning workers and starting, advancing or cancelling runs
are refused (`runtime.running_session`); `lado answer` with no session skips its gates.
`spawn_worker` needs `role` unless the session has one worker role (`Environment.role`);
the lead's instructions say which, and list each role and flow with its kit.
`lado start` (also a resume) prints who leads (`lead: ...`) and, on stderr, how each kit
supervisor that does not lead is used (its lead skill, the MCP servers the lead does not
get, a supervisor that lists no skills).
When LADO's built-in supervisor leads, each kit supervisor that does not lead (but the
default kit's) gives it a skill `lead-<kit>` (`runtime._write_lead_skills`, at each start
and resume, once the session is taken): in the lead's config folder,
`lead-skills/lead-<kit>/SKILL.md` holds that supervisor's prompt and the paths of the
skills its `skills:` names, copied (links followed) into `lead-files/<kit>/<skill>/` in
that kit's versions. `lead-files` is no skills folder of any CLI (Kilo and OpenCode find
SKILL.md at any depth under their skill paths) but `AgentSpec.read`; the lead's instructions name the
kits with a lead skill.
A worker started without a name (`spawn_worker`, also for a run) is named after its role,
made valid like a given name (`slug`: `Code Reviewer` gives `code-reviewer`): `developer`,
or `developer-2`, `developer-3`… when that is taken. A name is taken by a running agent of
that name or a branch `lado/<session>/<name>` still there (from a stopped launch or a
worker not finished), or by a start of that name still running (`spawn_worker of <name> is
still running; check list_agents` for a given one); `human`, `lado` and `supervisor` are
never chosen. A given name wins and is checked as before, but one whose branch is still
there without an agent of that name (a start cut before its worker was recorded, a
session of the same name forgotten) is taken over in both modes: the branch and its
worktree are removed when they hold no work (no commit the repository's `HEAD` lacks, no
file but the branch's, an ignored one such as an `.env` counted too), with a warning, else
the spawn is refused naming them and the `git worktree remove` and `git branch -D` that
remove them. A branch a flow run of the session has (the run `task/x`'s is
`lado/<session>/task-x`, the branch a worker `task-x` would get) is never taken over:
`branch <branch> belongs to run <run>; choose another name`.
`lado forget <session>` deletes a stopped session with its history and its artifacts (the
store's `remove_session` first, which also removes content files no record refers to that
are more than an hour old; the output counts the artifacts); it refuses a running one, and
one with open runs unless `--force`; worktrees and branches stay on disk and are listed.

`lado title <session>` prints a session's title (or `<session> has no title`); `lado title
<session> TEXT` sets it and `--clear` clears it (both together exit 2), through
`runtime.set_title`, printing `<session>: title "<title>"` or that it has none; for a
running or stopped session alike, the name and everything named by it unchanged. A title
with a hidden character (a line break, a tab, a line separator, a bidi control, a
zero-width space; `text.py`) is refused naming it (`a title is one line of visible text:
U+202E RIGHT-TO-LEFT OVERRIDE is not allowed`). Setting
or clearing is refused inside an agent (`LADO_AGENT` set), as `lado answer` is; reading is
not. `lado ls` prints the title, quoted, after the name; it tells whether a session runs by
its tmux on the socket the session recorded at its start, whatever the shell's
`LADO_TMUX_SOCKET`, and names a socket not the shell's at the end of a running session's
line (`pay "Payments"  ~/repo  (tmux socket lado-dev)`); a session that recorded none is
looked for on the shell's socket. Each agent's line has its name,
role, provider, status, for how long, the model it runs on (`-` while its CLI has named
none; docs/design/agents.md), then a worker's branch. The UI sets it too (the pencil in
the session's head, Rename… in the list; docs/design/ui.md, Session title). A title is
never set at the start and by no MCP tool.

`lado uninstall [--dry-run] [--keep-data] [--yes]` removes LADO (`uninstall.py`): it prints
its plan and asks `Uninstall? [y/N]` (`--yes` is required without a terminal; `--dry-run`
only prints), then stops the UI server and every session of this `LADO_HOME` with their
loops and viewers, waits up to 10 s for the agents' processes to end (an agent may run its
session-end hook first; one still running stops the uninstall with exit 1 before any
repository or file is touched, naming its session, its pid and `kill <pid>`, after which
`lado uninstall` runs again), ends LADO's tmux server when no other session is on its socket, removes
in each session's repository the worktrees and branches `lado finish` would remove without
asking and lists the others with their `git worktree remove --force` and `git branch -D`,
deletes `LADO_HOME`, and, only for the default `~/.lado`, removes the program last (`uv
tool uninstall lado`, `pipx uninstall lado<suffix>`). With another `LADO_HOME` the program
stays and its command is printed. Refused inside an agent, while `lado update` runs and on
a newer `lado.db`. `--keep-data` keeps `LADO_HOME` and the repositories, so a LADO installed
again resumes the sessions. The agent CLIs' own records of the folders stay
(docs/install.md, Uninstall).

Supervisor-started sessions: the supervisor proposes a new, independent session for a
problem it found or a new ticket by `ask_human` with the brief attached and the choice
`runtime.START_CHOICE` (`Start session <name>`, the one spelling, also in its
instructions); once the human picks it in the UI, its MCP tool `start_session(name,
question)` (`runtime.start_approved_session`) checks that the question is the calling
supervisor's of its session, answered with exactly that choice, and carries at least one
attachment (no two of one name), and starts the session with `resume=False` (a taken name
is `SessionExists`, so one approval starts one session) in the caller's repo with its kits,
provider, permission mode and without. Each attachment is copied into the new session's
scope (author `lado`, the summary naming where it came from), and its supervisor's first
message from `lado` carries them with the question, each artifact's author and the human's
comment; the brief never goes on argv or into the role. Nothing is stored for a proposal:
an unanswered one dies with its session's stop (its questions close); an answer stays
valid for a resumed supervisor, and after `lado forget <name>` it can start the session
again. The new session reports nothing back.

`lado artifacts list <session> [--run RUN]`, `lado artifacts show <session> <full-name>`
and `lado artifacts get <session> <full-name> [-o FILE]` list a session's artifacts, print
a text one and write one's bytes, also for a stopped session (docs/design/artifacts.md, The
human's side). `lado doctor` shows the store's size and warns about content no record
refers to that is older than an hour (the next `lado forget` removes it).

`lado telemetry [status]` says whether LADO sends anonymous usage statistics and its errors
to its maintainers, why not, and when it last sent (`telemetry.status_lines`); `lado
telemetry on|off` keeps the human's choice (refused inside an agent; `off` drops what is
queued), `lado telemetry show` prints the next daily report and the queued errors as the
sender posts them (no token); `lado telemetry send` (hidden) is the detached sender. None of
them migrates lado.db. `lado start` and `lado ui` ask once on a terminal before their work
(`telemetry.ask_if_needed`; Enter is off, EOF or Ctrl-C keeps no choice). What is sent and
where: docs/telemetry.md; how: `telemetry.py` (docs/design/modules.md).

`lado stats [--days N | --all]` prints how LADO was used on this machine in the last 30
days (`--days N`: N days, `--all`: everything kept; both, or an N that is no positive whole
number, exit 2), from lado.db's `usage` table (`state.py`, schema 27) and LADO's error
journal: sessions started and resumed; agents started per agent CLI and per role
(`<role>@<kit>`, `@?` for one spawned before 0.38.0, with a note), agents ended by
themselves, turn errors per CLI and kind; flow runs started per flow, ended, cancelled;
gates opened per kind, closed per answer, and how many of the human's answers with a
recommended choice took it (a cancelled or overridden gate is closed, never in that);
questions to the human; messages failed and dropped; LADO's own errors. A breakdown lists
the larger first, then by name, and wraps under itself. The first line names the period
in UTC and says nothing is sent; `Earliest record:` follows with `--all` or when the
earliest row is later than the period's start. It reads only, opens no connection and
starts no statistics sender (`cli.main` does not kick after it); it migrates lado.db as
`lado ls` does.

`lado model-server probe <address> [--key]` asks a model server in the human's network what
it is (`model_servers.py`): its type (`Ollama`, `LM Studio`, `OpenAI-compatible` or
`Anthropic-compatible`), its models, and the agent CLIs that can use it. The address may
lack its scheme (`http://` is added and the first line says `(added http://)`) and may end
in `/v1` or `/`, both dropped; any other path is kept, so `https://gw.example/llm` asks
`https://gw.example/llm/v1/models`. Another scheme, a user or password, a query or a
fragment in it is refused with exit 2. `lado model-server` alone prints its help.

It sends nothing that generates, at most one request per check, each cut at 5 s (its name
lookup included): `GET /v1/models` first, alone; when that gets an HTTP answer, at once
`GET /api/version` (Ollama), `GET /api/v0/models` (LM Studio), `GET /v1/models` once more
with `anthropic-version: 2023-06-01`, one `POST` with the body `{}` to each of
`/v1/chat/completions`, `/v1/responses` and `/v1/messages`, and a control `POST {}` to
`/v1/lado-no-such-api`, a path no server has: eight requests at most. Only the POSTs and
that second list request carry `anthropic-version`. The type is Ollama's or LM Studio's by
their own endpoints, else by the shape of the list asked without the header (Anthropic's:
an item `"type": "model"` or `has_more`; else OpenAI-compatible); the list asked with it
counts only when the first gives no list, so a gateway of both APIs (LiteLLM, which lists
in Anthropic's shape when it sees the header) is `OpenAI-compatible`, and an Anthropic API
that lists only with its header is `Anthropic-compatible` with its models; with no list
either way, by the APIs proved (the Messages API: Anthropic-compatible). The models come
from the same list. A POST proves its API when the
server refuses the empty body with 400 or 422 and a JSON object; when the control is
refused that way too, the server answers every POST alike and no API counts. No redirect is
followed (it would carry the key to another host); proxies and `SSL_CERT_FILE` come from
the environment. A CLI suits the server when the server proved the API its provider
declares (`Provider.server_api`): chat completions for OpenCode and Kilo, the Responses API
for Codex, the Anthropic Messages API for Claude Code, unless it refuses the server's type
(`Provider.refuses_server`): LM Studio's Responses API loses Codex's MCP tools, so there `not:` reads
`Codex CLI (its Responses API loses Codex CLI's MCP tools, so the agent could not talk to LADO)`. The
type decides nothing else. The CLIs come
in LADO's order (Claude Code, Codex CLI, Kilo CLI, OpenCode), here and in `lado model-server
list`, as in the UI. Exit 0:

```
http://192.168.1.10:11434 (added http://)
type: Ollama
models: llama3.1:8b, qwen2.5-coder:7b
CLIs: Codex CLI (Responses API); Kilo CLI, OpenCode (chat completions)
not: Claude Code (no Anthropic Messages API)
```

A model LM Studio types `embeddings` in `GET /api/v0/models` is marked in the `models:`
line (`models: qwen3-8b, text-embedding-nomic-embed-text-v1.5 (embeddings)`); other servers
give no such type, and their models are not marked. `models: none` for an empty list,
`models: no list (GET /v1/models: <status> | the answer is larger than 4 MiB)` for a list
it cannot read (not a failure); `CLIs: none` when no API
was proven, after `APIs: cannot be told: <address> answers <status> to any POST` when the
control was refused like an API; no `not:` line when every CLI suits. A POST with no answer in
5 s goes once more, for 15 s; an API still silent reads `Claude Code (Anthropic Messages API did
not answer in time)` on that line, is neither proven nor missing, `model-server add` saves the
server with a warning, Settings → Model servers says it under `APIs: cannot be told`, and `lado model add`
and a start on that API refuse with `the <API> of <server> did not answer in time: try again`. What the server
says (its model ids, a redirect's location) is shown as one line of visible text
(`text.one_line`). Each failure is one
line on stderr and exit 1: `<address> does not answer (connection refused | unknown host |
no answer in 5 s | …)`, with, in LADO's container (`LADO_CONTAINER`) for `localhost`,
`127.0.0.0/8` or `::1`, a second line naming `http://host.docker.internal:<port>` (LADO
does not try it); `<address>: TLS failed (<why>); a company's CA goes in the file
SSL_CERT_FILE names`; any 401 or 403 among the answers as `<address> asks for a key
(<status>): run lado model-server probe <address> --key` or, with a key, `<address>
refused the key (<status>)`; and `unknown server: <address> answered, but not as an
OpenAI-compatible, Anthropic-compatible, Ollama or LM Studio server (GET /v1/models:
<status>)` (a redirect as `301 to <location>` without its query; for a server that refuses
every POST alike, `; it answers <status> to any POST, so its APIs cannot be told` at the
end).

`--key` goes after the address and takes no value: the key is asked without echo on a
terminal (`Key of the server (not shown): `), else read from stdin with one line break
dropped (`printf '%s' "$KEY" | lado model-server probe https://gw.example/llm --key`), as
`lado project set --secret` reads a secret. `--key <value>` is refused without repeating
the value, an empty key too, and so is anything else the command does not take (a value
starting with `-`, a word left over, an argument of `-h`, a missing address): where
argparse would print a word of the command line, the usage and a fixed text instead (exit
1). An address urllib cannot read is refused with a fixed text, never the address, which
may hold a password (exit 2). The key is sent as `Authorization: Bearer` and `x-api-key`
and kept nowhere: no output, log, error journal or file of `LADO_HOME`; the command never
opens lado.db (`cli.NOT_MIGRATING`). A key sent over plain `http://` to a host that is not
`localhost`, `host.docker.internal` or a loopback, private or link-local IP address gets
`lado: warning: the key goes to <host> over plain http://, unencrypted; use https:// if the
server has it` on stderr before anything is sent (`model_servers.plain_http_warning`; no
name is resolved for it), and the probe goes on.

`lado model-server add <name> <address> [--key] [--replace]` probes the address as `probe`
does, prints its lines, and saves the server LADO recognised under the name
(`model_settings.py`, lado.db's `model_servers`, schema 38): its address (the probe's root),
type and the APIs it proved, never its models (they change on the server); then `Saved
model server "<name>".`, exit 0. Before that line, `same address as model server "<its
name>"` on stdout for each other saved server at the same address (not a warning: two
names on one address may carry two keys; the server is saved). Two addresses are the same
when, as the probe's roots, their scheme, host ignoring case, port (80 for `http`, 443 for
`https` when none is given) and path are, so `http://h:1234`, `h:1234/v1/` and
`http://H:1234/` are one; `--replace` does not count the server it replaces, and a probe
that fails prints no such line. A name is one line of visible text of 1 to 64 characters
without spaces at its ends, any script; it is taken and found ignoring case (`casefold`),
and a taken one is refused before any request: `a model server "<its name>" is saved
already; to change its address or key: lado model-server add "<its name>" <address> [--key]
--replace`. A probe that fails saves nothing and exits 1 with its line, which names this
command to run again (`… asks for a key (401): run lado model-server add "<name>" <address>
--key`, the container's hint `… a server on your machine: lado model-server add "<name>"
http://host.docker.internal:<port> (not tried)`); an address the probe does not take exits
2. `--key` is read and refused as the probe's (its fixed text names `add`; for both, a key
larger than 64 KiB is refused, never cut), and the key is
kept in `<LADO_HOME>/model-servers/<id>/key` alone (the folders 700, the file 600 whatever
the umask, written by a rename with no symbolic link followed on the way, by the writer of
LADO's secrets, `project_secrets.write_at`): never in lado.db, an output, a log or the error
journal. `--replace` probes a saved server's new address with the new key, or without
`--key` with its kept one, and replaces its address, type and APIs (and key): `Replaced
model server "<name>".`; its models keep it, and a probe that fails changes nothing. A
name starting with `-` follows `--` (`lado model-server remove -- -x`).

`lado model-server list` prints `NAME ADDRESS TYPE KEY CLIs`, one line per server sorted by
name ignoring case: `yes` under KEY when its key file is there, and the CLIs whose API it
proved when saved (`none` for none). It asks no server. With none: `No model servers. Add
one: lado model-server add <name> <address> [--key]`. `lado model-server remove <name>`
removes the server, its key file and folder: `Removed model server "<name>".`; while a
configured model uses it, it is refused, changing nothing: `model server "<name>" is used by
the models <model>, …; remove them first: lado model remove "<model>" …`, one command
naming every model on it, and the hint `or remove them with it: lado model-server remove
"<name>" --with-models` (exit 1). With `--with-models` it removes the models on the server
and the server in one transaction, with the defaults on those models, `Removed model
"<model>".` a line for each, `<CLI>'s default model is cleared.` a line for each default
that went, then the key folder and `Removed model server "<name>".` (Settings → Model servers
removes a server so after its confirmation). The three
commands migrate lado.db as `lado ls` does; `probe` alone does not.

`lado model add <name> --cli <cli> --model <model> --server <server>` saves a configured
model: a name (the rules of a server's name, its own namespace), an agent CLI by its
provider's name, the model as that CLI names it (spaces around it dropped) and a saved
server. A taken name is refused first (`a model "<its name>" is saved already; remove
it first: lado model remove "<its name>"`), then a CLI LADO does not know (naming those it
knows), an empty model, no server (`a CLI's own models need no saving; only a model on a
server is added: --server <server>`, the hint naming `lado model default`), a server no one
saved. LADO probes the server now with its kept key: one that does not answer, asks for a key,
refuses it or is no longer a server LADO knows refuses the model (`<the probe's line>; LADO
cannot check <model>`, the container's hint naming `lado model-server add "<server>"
--replace`); the API the CLI's provider speaks must be among the APIs it proves (`<server>
does not suit <CLI>: it has no <API>; it suits <CLIs>`, `it suits no CLI` for none); a
model the server types as embeddings (LM Studio's `(embeddings)` mark) is refused (`<model>
is an embeddings model on <server>; an agent needs a chat model: lado model-server probe
<address> lists the models`); then the model is checked against the server's list as against a CLI's (`<model> is not in
<server>'s list of models; lado model-server probe <address> prints the list`). A CLI that
refuses the server's type is refused with no request (`<server> does not suit <CLI>: <why>; <the
CLIs that run on it> do`).
Saved: `Saved model "<name>": <CLI>, <model> on <server> (<the check's text>)`, exit
0; refused: exit 1, nothing saved.

`lado model list` prints `NAME CLI MODEL SERVER` sorted by name ignoring case, running no CLI
and asking no server; with none: `No models. Add one: lado model add <name> --cli <cli>
--model <model> --server <server>`. `lado model remove <name>…` finds
every name first (ignoring case, a name given twice once): one no model has refuses the
command and removes nothing (`no model "<name>" is saved; lado model list names them`, `no
models "<name>", "<name>" are saved; …` for several, exit 1). Then it removes each in the
order given, `Removed model "<name>".` a line, and `<CLI>'s default model is cleared.` after
a model that was one, in the same transaction; their servers stay. A model another process
removed in between is named by that refusal after the others are removed (exit 1). `lado
model` alone prints its help.

`lado model default` prints `CLI DEFAULT MODEL SERVER`, one line per agent CLI in LADO's order
(`—` for none), running no CLI and asking no server; `lado model default <cli>` that CLI's
line. A session started without `--model` starts on its CLI's default as it is at each launch
(`lado start --model`). `lado model default <cli> <model>` sets the CLI's
default, replacing the one it had: `<model>` is a configured model of that CLI by its name
ignoring case, else a built-in model. An external one asks no server: `<CLI>'s default model:
<name> (<model> on <server>)`. A built-in one is checked as `lado start --model` checks a
model (`model_check.py`, the CLI's list read with the agents' environment): an alias or a
listed name is set, `<CLI>'s default model: <model> (<the check's text>)`; a name the list
lacks is refused; with no list it is set after `lado: warning: <why>: LADO cannot check
<model>; …` on stderr. Refused, exit 1, nothing changed: a CLI LADO does not know, a CLI not
installed (`<CLI> is not installed`), a name both a configured and a built-in model of the
CLI (`"<name>" is both a saved model of <CLI> and one of its own; rename the saved one:
Settings → Model servers`), a name only another CLI's configured model has (`"<name>" is a model of
<other CLI>, not of <CLI>`). `lado model default <cli> --clear` clears it, the CLI installed
or not: `<CLI>'s default model is cleared.`, or `<CLI> has no default model.`; a model with
`--clear`, or `--clear` with no CLI, exits 2.

`lado git-server add <address> --token [--kind github|gitlab]` saves a GitLab, github.com or
GitHub Enterprise server with the human's token, so that agents and LADO's own git reach it
over https without a password, and their `gh` with it (`git_servers.py`, lado.db's
`git_servers`, schema 41; its commit author from schema 42). The address takes `https://` when it has none, keeps a path (`https://example.com/gitlab`) and drops a
trailing dot of the host (`gitlab.corp.ru.` is `https://gitlab.corp.ru`); a user or
password, a query, a fragment, another scheme, a space, tab or control character, or a
host name with a character other than a letter, a digit, `-`, `.` and `_` is refused with
exit 2 (`not a git server's
address: <why>`, never naming the address). `github.com`, `www.github.com` and
`api.github.com` are `https://github.com`; another port, a path or `http://` there is refused,
exit 2 (`github.com is signed in to at https://github.com`), and so is `--kind` with it, exit
1, before the token is asked (`github.com's kind is GitHub: add it without --kind`). The
token is asked without echo (`Token of the server (not shown): `) or read from
stdin when that is no terminal; one given on the command line (`--token <value>`, `--token=…`,
a stray word) is refused without its value, as a model server's key, and an empty one too.
Then LADO asks each kind's API at once, one GET each, cut at 5 s and following no redirect
(the kind modules of `git_kinds/`): GitLab's `<address>/api/v4/user` with `PRIVATE-TOKEN`,
GitHub's `<address>/api/v3/user` with `Authorization: token` (for github.com
`https://api.github.com/user`, the only request). One kind that answers with its
user prints `GitLab, signed in as <login>` (`GitHub, …`), then `Saved git server <address>.`
and `Agents started from now on reach it; restart running agents to give it to them.`, exit
0. The token's rights are read too: GitLab's `<address>/api/v4/personal_access_tokens/self`
(GitLab 15.5 on; a token needs `read_repository` and `write_repository`, or `api`, which
holds both) and GitHub's `X-OAuth-Scopes` header of the user answer (a classic token needs
`repo`; a fine-grained token tells none). A token that lacks one is saved all the same, with
`lado: warning: the token lacks write_repository: agents can clone but not push` (`…neither
clone nor push` without the read right) and the hint `replace it with a token with the scopes
…: lado git-server add <address> --token`, exit 0; a server that tells no rights warns of
nothing. Refused, nothing saved, exit 1, with a hint: a token the server refuses (`GitLab at
<address> refuses the token` and the kind's token page with the scopes it needs; GitLab's 403
`insufficient_scope` says the token lacks `read_api`), even with `--kind`; a token every
kind's API refuses (a sign-in gateway in front of the server, or a token cut short: `<address>
refuses the token on GitHub's and GitLab's API alike`, hint `check that the token was copied
whole; a sign-in gateway in front of the server refuses any token too`), naming no kind (a
gateway that answers OAuth's `invalid_token` on every path is taken for GitLab, as one answer
cannot tell them apart); a redirect (`<address>
sends to <location>; give the server's own address`, nothing sent there); two kinds
answering (`… answers as GitHub and as GitLab; say which: --kind github or --kind gitlab`);
a server that does not answer (`<host> does not answer: the name is not found` / `the
connection is refused` / `it did not answer in 5 s`) or answers as neither kind; those two
name `--kind` in their hint. A certificate this computer does not trust is refused as `check`
tells it (below), with the authority it offers and the hint `trust it in Settings → Git
servers (Check), or give its certificate: lado git-server add <address> --token --certificate
<file>`. `--certificate <file>` is checked as `lado git-server certificate` checks it, before
the token is asked (`-` is refused with exit 2: stdin holds the token); the server is then asked trusting that certificate alone, and
it is saved with the server, or neither is (`the certificate of <address> is not signed by
the given certificate`, with the offer). With
`--kind`, a server that does not answer or answers as neither is saved as that kind with no
login, after `lado: warning: <address> could not be checked (<why>); saved as GitLab`; a
server recognised as another kind is refused (`<address> answers as GitLab, not GitHub`). An
`http://` address warns `the token goes to <host> over plain http://, unencrypted; use https://
if the server has it` and goes on. A server is its host and port: adding one already saved
replaces its address, kind, login and token, keeping its id and commit author (`Replaced
git server <address>.`). One host name holds one server, as git's ssh addresses of a host carry no port:
a server whose host name a saved server holds on another port is refused before the token is
asked and before any request (`<host> already has a git server, <its address>; LADO keeps one
server per host name, as git's ssh addresses (git@<host>:…) carry no port`, hint `remove it
first: lado git-server remove <its address>`). The token is kept in `<LADO_HOME>/git-servers/<id>/token` alone (folders 700,
the file 600, written by LADO's secrets writer as a model server's key), never in lado.db,
an output, a log, a git config file or a worktree. A git older than 2.31 on this PATH is
refused before the token is asked (`git <version> is older than 2.31, which git servers need;
update git, or remove the servers (lado git-server remove <address>)`). A save, a removal
and a check's login write hold one lock, `<LADO_HOME>/git-servers.lock` (never while a server
is asked); one waiting more than 10 s for another is refused (`another change of the git
servers is running; try again`).

`lado git-server check <address>` asks the saved server of the address's host and port again
with its saved token, as `add` does (every kind at once, 5 s each, no redirect followed), judges
the answers by its saved kind and reads the token's rights, storing nothing but the login of a
check that passes (so a server saved with `--kind` is no longer `not checked`). It works:
`Works: GitLab, signed in as <login>, may clone and push.` (`…; the token's rights are not
checked.` when the server tells none), exit 0; a GitLab token whose told rights do not grant
`api` (`read_api` reads the API only) still works for git and says so: `Works: GitLab, signed
in as <login>, may clone and push; glab cannot open merge requests: the token lacks api.`,
exit 0, and `add`'s first line ends `; glab cannot open merge requests: the token lacks api`
(GitLab's token hint is `scope api`). Any other outcome is `lado: <line>` and its
hint on stderr, exit 1: `GitLab refused the token: it expired or was revoked` (`replace it:
lado git-server add <address> --token`); `the token lacks write_repository: agents can clone
but not push` (as `add` warns); `GitLab takes the token, but it lacks the scope read_api` (a
server saved with `--kind`; the same hint); `<host> does not answer: it did not answer in 5 s` (or `the
name is not found`, `the connection is refused`; `check that this computer reaches it: the
company VPN or proxy; with LADO in Docker, its container`); `the certificate of <address> is
not trusted` or, for a server with a certificate that no longer fits, `the certificate of
<address> has changed since you trusted it` with `  Before     <name> · <first 8 bytes of its
SHA-256>…`, each followed by the authority to trust as three lines (`  Signed by  <subject> ·
<issuer>` — `  Certificate  <host> · signed by itself` (`signed by <issuer>` when the server
sends its own certificate alone) and a fourth line that it changes when renewed, a note for
an intermediate —, `  Valid      <from> to <until>`, `  SHA-256    <AA:BB:…>`) and
the hint `trust it in Settings → Git servers (Check), or give its certificate: lado git-server
certificate <address> <file>`; nothing is saved and nothing is asked. The authority comes from
the chain of a bare TLS handshake to the server (no request, no token; lado.git_certificates):
the chain's top when it signed itself, else its issuer by `CA Issuers` links (at most 3, 5 s
and 64 KB each, no header but `User-Agent`), else the highest one sent; it is offered only when
a connection trusting it alone reaches the server. Otherwise trust would not help: `the
certificate of <address> is not issued for <host>: trusting it would not help` (`ask the
server's administrator`), `… names its host only in the old Common Name field, which LADO
refuses` (`… to reissue it`), `… expired on <date>` (`… to renew it`), or `<host> does not
answer: TLS failed (<why>)`; `it redirects to <location>: add that address instead`; `it
answers as GitLab, not GitHub: remove it and add it again` (`lado git-server remove <address>,
then lado git-server add <address> --token`); `it answers as neither GitHub nor GitLab`. An
address of no saved server (`<address> is no saved git server`, `see them: lado git-server
list`) and a missing token file (`the token file of <address> is missing`, `replace it: …`)
send no request, exit 1; an address it does not take exits 2.

`lado git-server list` prints first `LADO's commit author: <name> <<email>>` (`-` for none),
then `ADDRESS KIND LOGIN TOKEN CERTIFICATE AUTHOR`, one line per
server by host, asking none: `not checked` for one saved with `--kind` unchecked, `yes`/`no`
for its token file, `until <date>` or `expired <date>` for its certificate (`-` for none), its
commit author `<name> <<email>>` or `-`; with none, `No git servers. Add one: lado git-server
add <address> --token`.

`lado git-server certificate <address> <file>` trusts the certificate file (`-`: stdin) for
the saved server of the address's host and port alone, replacing its certificate: `Trusted
<name> for <address>.`, the line of a check that follows (on stderr, with its offer, when the
check fails; exit 0 all the same) and the restart line. The file is a company's authority from
IT, PEM, one certificate or a chain: refused, nothing saved, exit 1, when it is larger than 1
MB (`<file> is larger than 1 MB`), holds no PEM certificate (`<file> holds no certificate`) or
every certificate in it expired (`<file>: the certificate expired on <date>`); LADO keeps its
certificates alone, no key or text, in `<LADO_HOME>/git-servers/<id>/ca.pem` beside the token
(600, the same writer, never in lado.db). `--clear` removes it (`<address> is trusted by this
computer's authorities again.`); with neither it prints `<name>, valid until <date>` (`expired
on`) or `No certificate: LADO trusts this computer's authorities for <address>.`. An address of
no saved server exits 1, a file with `--clear` 2 (`--clear takes no file`). A new token by
`add` keeps the certificate; removing the server removes it. A LADO before certificates reads
no `ca.pem`: after going back, git to that host fails as before and the file stays unused,
and removing the server there leaves its folder with `could not remove <folder>: directory not
empty`.

`lado git-server author <address> --name <name> --email <email>` sets the commit author of
the saved server of the address's host and port, without its token again: `Agents commit to
<address> as <name> <<email>>.` and `Agents started from now on commit so; restart running
agents to give it to them.`. `--clear` removes it (`Agents commit to <address> with LADO's
commit author, or your own git author without one.` and the same second line; also when there
was none), and with neither it prints `<name> <<email>>` or `<address> has no commit author:
agents commit there with LADO's commit author, or your own git author without one.`. When
LADO has no author and git knows none outside a repository (a server's repositories are not
known to LADO), the clear says `Agents cannot commit to <address> now: it has no commit
author, LADO has none and git knows none.`, LADO's hint line (below) and `Running agents
keep the author they started with until they restart.`, exit 0, and the show `<address> has
no commit author, LADO has none and git knows none: agents cannot commit there.` and the
hint; a git that cannot read its config is said in one line, exit 1, the clear kept. Exit 2 for an address it does not take, `--name` without `--email` or the
other way round (`--name and --email go together`), or `--clear` with either (`--clear takes no
--name or --email`). Refused with exit 1, nothing saved: an address of no saved server
(`<address> is no saved git server`, hint `see them: lado git-server list`), a name empty
after trimming (`the author's name is empty`) or holding `<`, `>` or a control character
(`the author's name holds no < or > or line break`), an email that is not text on both sides
of one `@` with no space, `<`, `>` or control character (`not an email address: name@host`),
either over 256 characters, and a git older than 2.36 on this PATH (`git <version> is older
than 2.36, which a commit author of a git server needs; update git`); clearing needs no git
version. 

Without an address, `lado git-server author` is LADO's own commit author (lado.commit_authors,
kept in lado.db, written into no git config): `--name <name> --email <email>` sets it, `Agents
commit as <name> <<email>> where no project or git server has an author of its own.` and the
restart line; `--clear` removes it, `LADO has no commit author now.`, the line of who agents
commit as now and the restart line (with nobody left, `Running agents keep the author they
started with until they restart.` instead, exit 0); with neither it prints `<name> <<email>>`, or `LADO has no
commit author: agents commit as <name> <<email>> from your git config.`, or `LADO has no commit
author and git knows none: agents cannot commit.` and `Set one in Settings → Git servers, or
run: lado git-server author --name "Your Name" --email you@example.com`. Setting or clearing it is the human's alone (`lado
git-server author is for the human; agent "<name>" cannot use it`, exit 1); the refusals,
exits and checks are a server's, but the git it needs is 2.31 (`git <version> is older than
2.31, which LADO's commit author needs; update git`). `lado git-server
remove <address>` finds the server by the host and port of the address, with or without its
scheme, removes it and its token folder, and `<LADO_HOME>/git-servers/` itself with the last
server: `Removed git server <address>.`; an address of no saved server is refused (exit 1).
The server goes first: a folder the disk keeps (a file of the human's in `git-servers/`) is
`lado: warning: could not remove <path>: <why>`, exit 0.
`lado git-server` alone prints its help; the commands migrate lado.db as `lado ls` does.
Settings → Git servers in the web UI does the same with the same rules (docs/design/ui.md,
Git servers).

What a saved server gives: each agent at its launch, and LADO's own network git at each call
(kits, packs, marketplaces, a clone or listing of a URL), gets through `GIT_CONFIG_COUNT`,
`GIT_CONFIG_KEY_<n>` and `GIT_CONFIG_VALUE_<n>`, per server: an empty
`credential.<scheme>://<host[:port]>.helper` (every helper set before it there is dropped, so
no other helper, a `store` of the global config included, keeps the token), LADO's helper
(`lado.git_credential`, run with LADO's own Python by its absolute path, so no `lado` on the
agent's PATH is needed), and `git@<host>:`, `ssh://git@<host>/` and `ssh://git@<host>:22/`
rewritten to the server's address; an ssh address with another port goes over ssh as before;
for a server with a certificate, `http.<address>/.sslCAInfo` naming its `ca.pem`, which git
takes for that address alone (its rewritten ssh addresses too; the trailing `/` keeps `/git`
from matching `/gitlab`) instead of the computer's authorities. No `GIT_SSL_CAINFO`,
`SSL_CERT_FILE` or trust store is set. `gh` gets no certificate: a launch with a GitHub server
that has one warns `gh does not get the certificate of <address>: agents' gh cannot reach it;
git can`.

Each agent's `glab` gets `GLAB_CONFIG_DIR=<its config folder>/glab`, where its launch writes
`config.yml` whole (folder 700, file 600, as glab wants), even with no GitLab saved, so the
human's own glab configuration is never read: update check and statistics off, git over
https, no prompt, and per saved GitLab server a host entry by its `host[:port]` with its scheme
(`api_protocol`), its path (`subfolder`), its `ca.pem` (`ca_cert`, for that host alone) and a
`PRIVATE-TOKEN` header from LADO's helper (`lado.git_credential … token`, with LADO's own
Python), which reads the token file at each call: a token replaced in Settings works at the
agent's next `glab` call, a removed server's sends none. No token is in the file. glab sends
such a header from 1.114.0 on. `glab auth status` says logged in, with its own note `No token
found` (the token comes by the header). glab has one client per repository: a call by a whole
URL of another host (`glab api https://<host>/…`) from a saved server's repository trusts
that server's certificate too, but carries no token; outside such a repository a host with
no entry gets the computer's authorities alone.

When the session repository's `origin` is on a saved server, every agent's instructions carry
one line about it, by the kind's tool (`gh`, `glab`): `The repository's origin is on GitLab
(<host[:port]>), a git server LADO signs you in to: use `glab` for its merge requests; it is
logged in already.` (GitHub: `gh` and pull requests), or why not: `…, but its tool `glab` is not
installed here, so you cannot open its merge requests; tell the human.`, `…, but `glab` here is
<version>, older than 1.114.0, which LADO needs to sign it in, …`, `…, but LADO has no token for
it, so `glab` is not logged in and git cannot push there; tell the human.`; a GitHub server with
a certificate adds `` `gh` does not get the server's certificate and cannot reach it; git
can.``. The tool is asked `--version` once per launch, for the origin's server alone, cut at 10
s, with a configuration folder of the call's own (glab writes one at any call); a version it
cannot read counts as fit. A missing or too old tool is warned, and the agent starts: `glab is
not on the agents' PATH: agents cannot open merge requests on <address>; install glab 1.114.0
or newer`, `glab 1.80.0 is older than 1.114.0, which LADO needs to sign it in to <address>;
update glab` (`gh is not on the agents' PATH: … install gh`). Another remote, or none, gets no
line and runs no tool.
The entries come after the `GIT_CONFIG_*` entries the agent's layers already hold; with no
server saved none is set. A host not in the list goes as before, and the global and system
git configs are never written. An agent gets the list at its launch: a server added or
removed reaches running agents after their restart; the helper of a removed server tells git
to stop (`lado: no token for <address>; add it again: lado git-server add <address>
--token`), so git never prompts. git reads `GIT_CONFIG_COUNT` from 2.31 on: while a server is
saved, a launch whose agents' git is older is refused before anything starts, and so is LADO's
own git for a saved server's address; with no server, nothing changes.

A server with a commit author gives agents, and not LADO's own git (which commits nothing to a
server), that name and email as author and committer in every repository with a remote on the
server, as git wrote the remote: `<address>/…`, the same with a user before the host
(`https://oauth2@host/…`), `git@<host>:…` and `ssh://git@<host>[:22]/…`, the forms whose
token LADO gives. The agent's launch writes `<its config folder>/git-authors/<server id>.gitconfig`
(only `[user]` `name` and `email`, mode 600, gone with the folder when the agent stops) and
adds, after the server's entries, `includeIf.hasconfig:remote.*.url:<pattern>.path` entries
pointing to it: eight for an address without a port, six for one with its own. In such a repository the server's author wins over the repository's
own `user.name`/`user.email`; `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME` and
`GIT_COMMITTER_EMAIL` in the agent's environment win over it, and the launch warns `<VAR> is
set for <agent>: it wins over LADO's commit authors`. A repository with no
remote yet (`git init` before `git remote add`) commits with LADO's author, else the human's
own; one with
remotes on two servers with authors takes the author of the server later by host. A
https remote whose host is written in another letter case (`GitLab.Corp.example`) or with the
scheme's own port (`:443`, `:80`) matches too, as git gives such a remote the token; an ssh
remote matches as written only, as git rewrites it to https only so. The condition needs git
2.36: while a server has a commit author, a launch whose agents' git is older is refused
before anything starts (`git <version> is older than 2.36, which a commit author of a git
server needs; update git, or clear the author (lado git-server author <address> --clear)`,
`the authors (…, …)` naming each server with one); without one, 2.31 is enough. A
running agent keeps the author of its launch until it restarts.

The commit authors' order (lado.commit_authors): an agent's commit carries the first of its
session's project's author, the author of a saved server a remote of the repository is on,
LADO's author, and git's own config. The launch lays LADO's author as plain `user.name` and
`user.email` entries before the servers' entries and the project's after them, so the later
wins; each wins over git's system, global and the repository's own config, and the author
variables above win over all (the launch's warning names them when any LADO author is set,
also a project's variable of that name). LADO's or a project's author needs git 2.31: a launch
with either set and an older git is refused (`git <version> is older than 2.31, which LADO's
commit author needs; update git, or clear it (lado git-server author --clear)`; for a
project's: `… a project's commit author needs; … (lado project author <id> --clear)`). LADO's
own network git (kits, packs, clones) gets no author.

`lado ui` prints (or opens) the local link with the token, then, when the running server
has a link for another device, `From another machine: <link>`: it asks the server
(`GET /api/access` with the token, `run.access`), so `LADO_PUBLIC_HOST` and, in a
container, `LADO_LISTEN` of the server's environment decide, not the shell's; a server that
does not answer it (an older one) gets no such line. In a container with `--no-open` that
line goes to stderr, so stdout stays the one local link. The rule for the link:
docs/design/ui.md, Server, Host.

`lado ui --host H` or `--port N` while the server runs on another address restarts it there
(the running server's port when only a host is given, its host when only a port; `--port 0`
keeps the port) and says so on stderr: `lado: restarted the LADO server on 0.0.0.0:8000 (it
ran on 127.0.0.1:8000)`; a running server of another version is restarted where it ran,
`lado: restarted the LADO server: <old> -> <new>`, both lines when both differ. The old
server is stopped and its lock held until the new start (as `lado update` holds it), and the
start's throttle (`LADO_HOME/server-start`, below) is written before the stop and again
before the lock is let go: an agent's hook or `lado mcp` that finds no server meanwhile
waits for the new one instead of starting one on LADO's default address. A server that
comes up elsewhere all the same (another command started it) is an error, exit 1, naming
`lado server stop --force`, as is an old server that does not stop. In a container
another address is refused: the container's `.env` sets it.

`lado server` (and so `lado ui`, which starts it) keeps `/tmp/lado-<uid>` for the socket
agents will reach it by, whatever `TMPDIR` is: a link, a file or another user's folder there
stops the start before the UI's port is taken, exit 1, `lado ui` showing the same line
after `the LADO server ended as it started`:
`cannot open the Agent API: /tmp/lado-<uid> is a link; LADO uses only a folder of your own
there: remove the link and start the server again` (a file: `is not a folder; … remove the
file and …`; another user's: `belongs to uid <n>; LADO never uses another user's folder:
ask that user or the machine's administrator to remove it, then start the server again`).
No setting moves it. The server makes the folder 700 and the socket 600 and removes the
socket when it stops; the folder stays, as the agents' temporary folders may be in it. The
socket of a server that died without its stop (`kill -9`) is removed by whoever next finds
the server's lock free: any LADO command that looks for the server (`lado server stop`,
`lado ui`, `lado doctor`, ...), the next server's start, `lado uninstall`; only a socket at
the path this `LADO_HOME`'s server would open, nothing else that lies there.

By default (`server` mode, `LADO_AGENT_API` unset or `server`) the agents reach LADO
through the server, and LADO starts it when it is down (docs/design/agent-api.md, The start
on demand): it runs in the background while sessions run, so one stuck session does not slow
the others, and the agents' hooks and `lado mcp` touch no file of LADO.
`LADO_AGENT_API=inprocess` is the old way, for now: each hook and `lado mcp` does LADO's
work in its own process, and no server is needed. Every launch writes its mode into the
agent's environment; an agent launched without it (by a LADO before 0.52.0) runs
`inprocess`. `lado start`, every form,
makes sure the server of its `LADO_HOME` runs and answers before it makes anything: it
starts one and waits up to 15 s, printing `lado: started the LADO server for the agents:
<url> (pid <n>)`; one that does not come up refuses the start with the server's reason and
`see <LADO_HOME>/server.log`, exit 1, no session made. `lado attach` starts a server that is
down without waiting, also within 10 s of the last start (the throttle below spares the
hooks, not the human's command); `lado start` of a session that runs, refused as already
running, starts it only outside those 10 s. An agent's hook or `lado mcp` that finds no server starts the one of
its own `LADO_HOME`, once (`started lado server (pid <n>)` in `hooks.log`); without
`LADO_HOME` (an agent in a container) it starts nothing. While a start has not come up, no
other is tried for 10 s per `LADO_HOME` (`LADO_HOME/server-start`, its time, removed by the
server once it is up), but by `lado start` and `lado attach`; a server that came up and then
died is started again by the next hook at once. Two starts at once leave one server. A
server started so is no process's child (its parent is the system's, in a session and
process group of its own): stopping the session whose agent started it, however its CLI
ends its children, leaves it serving the other sessions. It runs with the caller's settings (`LADO_HOME`,
`LADO_TMUX_SOCKET`, `LADO_AGENT_API`, `LADO_REPOS`, `LADO_ENV_DIR`), never an agent's token,
config or temporary folders, in `LADO_HOME`, and its line in `server.log` ends `, started by
<who>` (`cli:start`, `cli:attach`, `hook:<session>/<agent>`, `mcp:<session>/<agent>`, `ui`
for `lado ui`'s, `update` for one the `lado ui` or a session's `lado start` of `lado update`
starts: the update sets `LADO_STARTED_BY=update` for those commands only, which no server
or agent takes, and which a LADO before it ignores, so a rollback's server says `ui`).
`inprocess` mode starts no server. A server writes its start line first: its warnings and notes
(the address open to other machines, the container's note, `LADO_PUBLIC_HOST` refused, the
web UI's bundle missing) follow it in `server.log`.

`lado server` while the server of its `LADO_HOME` runs (or starts) starts nothing and exits
1 within 2 s (it tries for the server's lock that long, as a check of the lock by another
command or an agent's hook holds it for a moment), naming what works: for the address it was asked for (`--port` not given, or 0: the
running one's) `lado: a LADO server already runs at <url>; open it with lado ui; to stop
it: lado server stop`, for another one `…; to move it to 0.0.0.0:8000 run lado ui --host
0.0.0.0 --port 8000; …` (in a container, where `lado ui` refuses another address, `…; in a
container its address is set by the container's .env; …`); while sessions started in `server` mode run, the stop part is `it
serves the running sessions <a>, <b>: to stop it anyway: lado server stop --force (their
agents start it again at their next step)`. A server still starting gets the line without
its URL and address part.

`lado server stop` stops nothing while sessions need the server: sessions of its
`LADO_HOME` not stopped and started in that mode (their passes run in the server, below).
It exits 1 with `lado: the LADO server serves the running sessions <a>, <b> (started in
server mode): stop them first with lado stop --all, or stop the server anyway with lado
server stop --force; their agents start it again at their next step`. A server still
starting (its lock taken, no `server.json` yet) is refused alike; with no server and the
lock free it says `The LADO server is not running.` whatever sessions are recorded.
Sessions of `inprocess` mode and stopped ones refuse nothing, nor does a `lado.db` it
cannot read (a newer LADO's): the stop then goes on as without sessions. `lado server stop
--force` stops it all the same and adds `lado: the running sessions <a>, <b> start it again
at their agents' next step (stop them with lado stop --all)` on stderr, exit 0: their next
hook starts it again (an agent's stop hook starts none, so `lado stop` with the server down
leaves none behind). A stop, forced or not, waits for a server still starting and stops
it; a lock held without a server for 12 s is an error naming it; to keep it down, hold its
lock (`LADO_HOME/server.lock`), as `lado update` and `lado uninstall` do while they run.
While they hold it together with the update's lock (`LADO_HOME/update.lock`) an agent's
hook that finds no server asks for none and queues its event at once (`hooks.log`:
`unreachable: LADO keeps the server down (lado update or lado uninstall runs); queued
(starting)`), and `lado mcp` tries again for its 10 s (an update that moves the server, as
0.51.0's `lado ui --port` does after resuming the sessions, keeps it down for a second or
two), then fails; the next server applies what was queued, with no notice of an outage
unless it waited over a minute.
`--force` goes only with `stop`.

What a stop waits for: the server's open UI requests up to 1 s, then the sessions' passes it
runs and its socket's watcher together up to 4 s. A server whose stop hangs beyond that ends
itself 8 s after its first stop signal (SIGTERM, Ctrl-C), exit status 1: `server.log` gets
`lado: the LADO server did not finish its stop in 8s; ending it now; its threads:` and what
each of its threads was doing, and the error journal `server:stop`. The commands that stop
it (`lado server stop`, `lado update`, `lado uninstall`, `lado ui`'s restart) wait up to
12 s, so they go on without a word; past that they refuse with `the LADO server (pid <n>)
did not end in 12s`. An Agent API request under way is not
waited for: its client (a hook, `lado mcp`) tries it again under the same id on the next
server, which processes it once; a process it started for the request (a git) ends by
itself.

A session started in that mode has no `lado loop`: its regular passes (the sweep, the window
check) run in the server, a thread per session, under the same lock file
(`LADO_HOME/loop/<session>.lock`), and its start line in `loop.log` ends `in lado server`. The
server takes such a session within a second of its start, whatever started it; while the
server is down its passes wait for it. `lado attach` on such a session starts the server, not
a `lado loop`; `lado ls` names the server in its line while no thread runs its passes (a
session started less than 3 s ago while the server runs is not one yet: the server takes it
within a second): `(the
LADO server does not run this session's passes: unconfirmed messages are not retried; run
\`lado attach <session>\` to start it; see <LADO_HOME>/server.log)`. `lado stop` waits for the
server's thread to end, as for `lado loop`. The session keeps the mode of its last start: a
session started before LADO recorded it keeps its `lado loop` until it is started again, and
one started again in `inprocess` mode gets its `lado loop` back. A `lado loop` started by
hand while the server runs the session exits at once, as a second `lado loop` does.

`lado doctor` has a `LADO server` line after `LADO's folder`, in both modes, and starts
nothing: in `server` mode, the default, `[ok  ] LADO server: running at <url> (pid <n>),
its Agent API answers` (one `GET /` on its socket, 2 s at most), `[FAIL]` with `running
(pid <n>), but its Agent API does not answer at <path>: <why>`; with no server running,
`[FAIL]` with `not running; agents in server mode need it` and the hint `an agent's hook or
lado start starts it; by hand: lado ui` while sessions started in `server` mode run, else
`[info] LADO server: not running (a session's start starts it)`, which fails nothing: the
server runs only while sessions do. With `LADO_AGENT_API=inprocess` the same as `info`
(`not running (lado ui starts it)` when none runs), which fails nothing. A `server.json` found with the
server's lock free, a server killed or crashed, is one `server:died` line in the error
journal, whoever finds it first (`lado doctor`, `lado ui`, the next server's start, ...); a server started in the
background whose start is refused is one `server:start` line.

`lado bug-report` prints a warning (the issue is public, nothing is sent until the human
submits GitHub's form, a vulnerability goes to private reporting), the bug report and
`Open a new issue: <link>` (`bug_report.build`; docs/design/modules.md); then, only when stdin and stdout
are terminals and a browser can show (`bug_report.can_show_browser`), asks `Open it in the
browser? [y/N]`: `y` runs `webbrowser.open`, one that fails prints `could not open a
browser: open the link above`, anything else (Enter, EOF, Ctrl-C) opens nothing; exit 0.
It does not migrate lado.db (a newer one is reported as it is) and is refused nowhere,
also not inside an agent. Its `Server:` line says `not running` or `running, loopback
only` / `open to the network` by the running server's `server.json`. The UI's Report a bug
page shows the same report (docs/design/ui.md, Report a bug).

Gates: a run that enters a gate state, or would enter a state more often than its
`max_visits`, waits for the human with an open gate (`lado ls`: `gate #<id> waiting:
<question>`). An approval gate has exactly the outcomes `approved` and `rejected` and is
answered `approve` / `reject`; a choice gate with one of its outcome names; a loop limit with
`continue` (enter the state anyway, the visit counts) or `cancel` (cancel the run). The
supervisor gets LADO's request for its recommendation, `recommend on gate #<id>: <run> at
<state>` (docs/design/agents.md; in its own `flow_advance`'s `notices` when its move opened the
gate). The answer and its comment become the next step's note, after which the note that led to the gate
follows in the body; when a worker gets the next step, the supervisor gets one line
`flow <run>: human answered <option> at <state>`.

A step's text (`runs.step_text`) has the task, the step's `do` (with `This step must
write: ...`, the `produces` names as its agent writes them, bare for a run's worker and
`<run>/<name>` for the lead), then the previous step's note with its artifacts, then
`Artifacts this step reads (read each with read_artifact):`, a line per name in its `reads`
with the artifact's latest record (`- <name>: <title> — <summary>`, named as its agent
writes it; `no record yet`; never the content), then on a later visit of the state
`Your artifacts so far` of its own `produces` that have a record, then the outcomes. A
record attached to the previous step's note is named only there. The records are read when
the step is told, so `lado flow-set` keeps them: a run set to `implement` with
`reads: [design]` is shown the latest design, and the flow-set reason is the previous
step's note. A human's comment at a gate reaches the next step only (its note).

`lado answer <session> <gate-id|run> <option> [-m COMMENT]` answers a gate. Without the
option it asks: with no arguments about the open gates of all sessions (a list to pick from
when there are several), and after each answer it goes on with the open gates of that session
until none is left or the human presses Enter on an empty line. It shows the question, the
one-line summary of the note that led to the gate with its artifacts, the supervisor's
recommendation (`Supervisor recommends: <option>`, or `Supervisor's recommendation:`
without one, ` (disagrees with <agent>)`, its first line; `Supervisor is preparing a
recommendation…` while asked, `The supervisor gave no recommendation.` when missing;
`cli._recommendation_lines`), then under
`Artifacts it reads:` a line per artifact of the gate state's `reads` but those the note
carries (`runs.gate_reads`: `<run>/<name>: <title> — <summary>` of its latest record, or
`no record yet`), and the numbered options, the recommended one marked `← supervisor
recommends`; when the note has a body or an artifact, the gate reads one, or a
recommendation is asked or given, `v` shows the whole text in `less -R` (printed when there
is no `less`): the note, the recommendation in full, each of its artifacts as attached,
then each artifact the gate reads as of its latest
record (a text one's content, else its type and size); then it asks again. The records and
the gate are read at each show, also after `v`: a write while the gate is open shows, and
the human approves the latest. A loop limit reads none. A gate whose run's flow cannot be read is
shown with its problem and left open (the supervisor's `flow_cancel` moves it), and
`lado answer` goes on with the other gates. When a gate opens, LADO opens a tmux popup (`display-popup -E`, titled
`LADO: waiting for you (session <name>)`, a rounded soft orange border around the
terminal's own colours from tmux 3.3 on, tmux's plain border on 3.2, none before 3.2;
`lado doctor` warns about both) running `lado answer <session> <gate-id>` on each client
attached to the session; with no client attached, nothing opens and the gate waits in
`lado ls`. tmux does not stack popups: a second gate is asked about in the open popup after
the first answer. Closing the popup leaves the gate open. `lado answer` and `lado flow-set`
refuse to run inside an agent (`LADO_AGENT` set).

A gate is answered with `lado answer`, the popup, or the UI server's API (the gate's card in
the session's chat; docs/design/ui.md, Flow gates); all go through `runs.answer`, and
`runs.answer_text` is the one line that says what the answer did. Two answers at once: the
second is refused (`closed already`). While `lado answer` waits for the human on a terminal
(the option, the comment), it checks every second (`cli.POLL`) that the gate is still open;
when it was answered elsewhere, it drops what was typed (`tcflush`), prints `Gate #<id> was
answered elsewhere: <answer> by <who>` and goes on with the session's open gates, or ends
with `No more open gates.`, which closes the popup. Without a terminal (a pipe) it does not
check.

Flow tools return short results: the run, flow, state, status, who acts, outcomes, the
artifacts the step `produces` (full names), gate, visits, the note's summary and the run's language; `flow_status(run=...)` adds the task,
reason, worktree and branch. What the supervisor's own `flow_start` or `flow_advance`
causes (a step that needs a worker, a gate, the run's end) comes back in the result's
`notices` instead of as a message; what others cause (a worker's advance, the human's
answer) still comes as a message. A "step <x> needs a <role>" message still waiting in the
queue is dropped when that worker is spawned for the run. `flow_start(human_language=...)`
stores the human's language with the run (e.g. `ru`), and every step message asks for
`note_summary` and `note_body` in it, since the human reads them at gates; the flow's gate
questions stay as written.

`lado flow-set <session> <run> <state> --reason TEXT` puts a flow run into a state: the
human's override, past a gate or a loop limit; it closes the run's open gate as `overridden`.
`lado ls` shows each open run with its state and who acts next.
A run whose flow snapshot cannot be read (`runs.SnapshotError`) is shown with its problem
and the rest goes on: `lado ls` prints the reason instead of who acts or the gate it waits at, `flow_status` gives
it `problem` and no outcomes, a resume reports it on stderr and in the `session resumed`
body; only `flow_cancel` moves it (advancing, answering and `lado flow-set` refuse with
the error), and who acts without the flow is `runs.acting_or_problem`, for the core and
the UI alike.

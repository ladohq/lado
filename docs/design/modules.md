# Modules

What each module and folder of the repository does, in detail. Moved from AGENTS.md's
Layout (LAD-82); AGENTS.md keeps one line per module.

- `src/lado/`: the Python package.
  - `cli.py`: the `lado` command; its console script is `console.py`, which refuses native
    Windows in one line (WSL2) before importing `cli.py` (termios, fcntl). `doctor.py`: environment checks; a provider's state
    (installed, version, tested version, warning) is `doctor.provider_status`, which
    `lado doctor` formats and the UI's `GET /api/providers` serves. A `doctor.Check` has
    one `level` (`OK`, `INFO`, `WARN`, `FAIL`; printed `[ok  ]`, `[info]`, `[warn]`,
    `[FAIL]`; exit 1 only for a `FAIL`). No provider is required: a missing one is `info`
    with its install hint, an installed one with an untested version `warn`, and only
    none installed is one `FAIL` (`Agent CLI: no agent CLI installed`, every install hint).
    `git` (after `tmux`, `check_git`) is the folder check's own look, `runtime.git_version`:
    `FAIL` with the core's text and hint when git is missing or does not run, `WARN` below
    `runtime.GIT_MIN` (2.31: `gitpaths`' `--path-format=absolute`), else `OK`.
    `git author` (after `git`, `check_git_author`, no line when git does not run) asks
    `lado.commit_authors` as a fresh start outside a project would: `OK` with LADO's commit
    author, else with git's own `user.name` and `user.email` from `/`, else `WARN` with the
    fresh start's hint (`runtime.AUTHOR_HINT`, the same in LADO's container); a busy lado.db
    counts as no LADO author; it never prints a name or an email.
    `git server <address>` (after `git author`, `check_git_servers`, one per saved server,
    none without one): `git_servers.check` with `save_login=False`, as doctor writes nothing;
    all in a pool started before the model servers' probes and collected after them; `OK` with
    its `Works:` line (`WARN` with the replace hint for a GitLab token without `api`), else
    `WARN` with its line and hint (also a `Refused`, a saved address the
    address rule no longer takes, an `OSError`), never `FAIL`; one `INFO` `git servers` line
    `NOT_AT_SCHEMA` at another schema. `glab`, `gh` (`check_host_tools`, one per tool of the
    saved servers' kinds, on the agents' merged PATH by `git_servers.tool_state`): `OK` with
    its `--version` line, `WARN` missing or older than the kind's `tool_oldest`.
    `GitHub login outside LADO` (after them, `check_github_login`): the GitHub variables of
    the layers and projects no agent gets, by name (`_unused`), then `gh`'s own login
    (`_own_login`: `gh auth token` in the layers without their token variables, `_gh_token`;
    a `gh` that fails or takes longer than `GH_WAIT` seconds is none), with where to add github.com
    while it is not saved (`_github_missing`: no lado.db, or one without it; a lado.db of
    another schema is not read and gets no hint) (docs/cli.md); `GitLab login
    outside LADO` (`check_gitlab_login`): the GitLab variables no agent gets, by
    `_unused` with their names, an `OAUTH_TOKEN` agents keep
    (`GLAB_KEPT_TOKENS`, which glab sends to a GitLab not in the list), then glab's own login,
    its configuration read as text (`GLAB_LOGIN`); the checks of
    lado.db through `_busy`, whose lado.db locked past its wait is one `WARN` `git servers`
    line `BUSY`, never a failed doctor.
    `Workspace` (after the git servers, `check_workspace`, always; the workspace,
    `projects.workspace`: [projects.md](projects.md)): `<path> (LADO_REPOS)` or `<path>
    (default)`, `OK` for a folder, `INFO` for one not made yet, `WARN` for a path that is no
    folder or LADO may not look at (one `stat`, never `exists()`, which raises there on some
    Pythons), a folder LADO may not write in (a probe file made and removed, never
    `os.access`: a Docker Desktop bind mount shows its root as 0:0; the probe is
    `projects.workspace_problem`, shared with `projects.create`) or a `LADO_REPOS` that is
    not absolute (ignored for `~/workspace`, whose state that line does not check).
    `Projects` (after `Workspace`, `check_projects`, once LADO has a project or
    `<workspace>/projects` exists): `OK` with how many, `WARN` with each finding joined by
    `; `: a project whose folder is not found, foreign entries of `projects/`, a
    `projects/` that is the human's own folder or no folder; it reads lado.db as it is (no
    lado.db made, an older schema `INFO` not checked).
    `Project variables` (after `Variables from outside`, `check_project_variables`):
    `INFO` naming each project whose variables or secrets share a name with the outside
    folder's (`projects.overrides`, which the project's page shows too), the names only;
    none, no lado.db or an older schema: no line. `Project
    secrets` (`check_project_secrets`): `WARN` naming, by project and file, each file of a
    project's secrets folder its agents do not get and each such folder not used, with why
    (`project_secrets.unused`, which the project's page shows too), never a value; all usable, no lado.db or an older schema: no
    line.
    `Agent config folders` warns about each folder under `LADO_HOME/agents/` that no
    running agent uses (`runtime.stray_config_dirs`), with its `rm -rf`: an older LADO wrote
    kit MCP secrets there. Files and names starting with `.` (Finder's `.DS_Store`) are no
    agent's folder, at either level. The UI's system panel (`GET /api/system`) takes its facts from
    `doctor.system_info` (version, OS, installer, home, schema, tmux, git's version or
    `not installed` / `does not run`, never its path, providers, kits,
    session counts, on a Mac where it and LADO's tmux server run, `gui_places`, also
    `lado doctor`'s Graphical session, the update check and the last update's result) and
    the text to copy for
    an issue from `doctor.report(system, server)`: no address, path, repository, session
    name, token or message, only whether the server runs and is open to the network (a
    `ServerState`, its uptime when the server itself asks; None is `not running`) and
    whether LADO_HOME is set.
  - `bug_report.py`: a bug report for a new GitHub issue (openspec change bug-report), the
    one builder for `lado bug-report` and `GET /api/bug-report`: `build` gives a `Report`,
    `What happened`'s placeholder, `doctor.report`, the UI's browser line (checked against
    `BROWSER_LINE`) and the error journal's lines of the last `WINDOW` (30 days, both
    files; `errors`) grouped by kind (`kinds`: by `fingerprint`, a line without one by type
    and where; newest first; at most `MAX_FRAMES` innermost frames). Of a line it reads
    only `READ`, never the message, traceback, session or agent. `url` is GitHub's new
    issue form (`ISSUES_NEW`, title and body in its query) of at most `MAX_URL` characters:
    the oldest kinds leave its `body`, counted in a last line, `text` is never cut.
    `can_show_browser`: on macOS the graphical session (`gui_session.place`), else
    `DISPLAY`, `WAYLAND_DISPLAY` or `BROWSER`. It sends nothing.
  - `update.py`: upgrading LADO, no tmux, providers or UI: PyPI's JSON of the package
    (`fetch_index`; `latest` skips pre-releases and yanked ones, with `pre` it takes the
    newest of all; `release` finds a named one; `release_schema` reads `SCHEMA_VERSION` of
    a release's `lado/state.py` from its `py3-none-any` wheel, checked against the index's
    sha256), what an update of this LADO is offered
    (`offered`, the one rule for the check, `lado update` and the UI's plan: the newest
    final release, for a LADO that is itself a pre-release, a release candidate, the newest
    of all; docs/release.md), the one PEP 440 comparison (`newer`, `same`, `prerelease`;
    not `gitcache.latest`, which sorts kit tags), a version as printed (`shown`: `X.Y.ZrcN
    (pre-release)`, `lado doctor` and its report), the daily check (`check`:
    `LADO_HOME/update-check.json`, a look at most once per `CHECK_EVERY` and
    `CHECK_TIMEOUT` seconds, a failure kept there too, for `lado ls`, `lado doctor` and the
    UI's `GET /api/update` alike; the file keeps the kind it looked for, `pre`, and one of
    the other kind, or without the key for a pre-release, is stale;
    `LADO_NO_UPDATE_CHECK=1`: no look and no line; in a container it names the new
    version's image, `IMAGE:<version>`, and no command instead of `lado update`:
    `available_line`), the published image's name (`IMAGE`, `ghcr.io/ladohq/lado`, the one
    in code: the Release workflow, docker/compose.yaml and `scripts/release_notes.py` are
    tested against it), whether LADO runs in its container (`in_container`:
    `LADO_CONTAINER` set, not empty, not `0`, which only the image sets; never guessed from
    `/.dockerenv`; the one answer for the CLI, `lado doctor`'s LADO line and report (its
    `Server:` line says `in a container` instead of loopback or open to the network), and
    the UI server, whose `run.serve` and `lado ui` pass it to `run.Listening.of`), the
    installer (`installer`: by this
    LADO's `sys.prefix`, a uv tool with `uv-receipt.toml` or pipx with
    `pipx_metadata.json` of lado from an index, else None,
    also for an editable, folder, git or URL install of lado; its `command` installs
    exactly the version, `uv tool install lado==X` with the receipt's `--python` and
    `--with` again, never `uv tool upgrade`; it refreshes lado's index entry (uv
    `--refresh-package lado`, pip `--no-cache-dir` in pipx's one `--pip-args`), since a
    cached index may not have a release PyPI's JSON already shows; `lost` names what it cannot repeat; `binary`
    is `<prefix>/bin/lado`, never one on PATH), `installed_version`, the mark of an
    update that did not finish (`LADO_HOME/update.json`, `Pending`) and the result of the
    latest update, `LADO_HOME/update-result.json` (`Result`, `write_result`,
    `read_result`): the one exchange between LADO versions, format 1 in the module's
    docstring, which only grows (a reader passes over unknown keys and names a higher
    format as a newer LADO's). `remover` is the argv that removes this install, whatever
    its source (`uv tool uninstall lado` by `uv-receipt.toml`, `pipx uninstall
    lado<suffix>` by `pipx_metadata.json`, else None), for `lado uninstall`. `uv_bin_dir`
    is the folder of a uv tool's `lado` executable from its receipt's install-path (None
    when it cannot be read or names none), for `self_update`'s commands by hand. Tests:
    `LADO_UPDATE_INDEX` (a local file instead of PyPI), `LADO_UPDATE_INSTALLER` (an
    installer's argv, given the version as its last argument), `LADO_UNINSTALL_REMOVER`
    (the remover's argv) and `LADO_UPDATE_PREFIX` (the install's prefix instead of
    `sys.prefix`).
  - `guide.py`: the web UI's first-run guide on the server (openspec change
    first-run-guide, docs/design/ui.md, First-run guide): its record in
    `LADO_HOME/guide.json` (`Record`: completed, the ids of the hints shown, tips off; not
    lado.db, which may not exist at first start), changed by `change(action, ids)` under one
    lock with an atomic replace (`shown` a union; ids of `ID_RE`, the server keeps no list
    of hints); a file that cannot be read is journaled (`guide:read`) and counts as none.
    `facts(has_db)`: a model connected (a configured model, i.e. a saved server's model
    ticked for an agent CLI, or a CLI logged in by `provider_check`'s snapshot, waiting up
    to `WAIT` for its first check) and an author in effect (LADO's, or git's own by
    `git_entries.git_author`). `now` is what `GET /api/guide` answers: with no record, it is
    made once the model is known (completed when one is connected), else the guide counts as
    completed (`UNKNOWN`) and nothing is written, and a mark made meanwhile starts from
    `UNKNOWN`; a record not completed with a model and an author in effect is completed
    (the guide starts by itself only while one is missing); under `LADO_GUIDE=0` (`off`)
    a GET computes and makes nothing (`restart` still writes). `missing(id, marker)`
    journals a marker the UI did not find (`ui:guide`, `GuideMarkerMissing`), once per id
    while the server runs.
  - `telemetry.py`: LADO's own errors and, with the human's yes, usage statistics
    (openspec change usage-telemetry, docs/telemetry.md); standard library and
    `lado.state` only at its top; the bounded append and the scrubbed form it re-exports
    from `error_lines.py`. `record_client` journals a client's error that `POST /errors`
    took, with both versions, and queues nothing of it for the statistics (its fields come
    from the agent's process). `record(where, exc, ...)` is the
    one capture of an unexpected exception (never raises; `state.SchemaError` is none): a
    JSON line in `LADO_HOME/errors.jsonl` (mode 600; time, version, where, type, message,
    traceback, session, agent, and the scrubbed form's `chain`, `stack`, `fingerprint` and
    `provider`, which a bug report reads; LADO 0.37's lines lack them, and so does a line
    whose `scrub` failed: that line is still written and nothing of it queued, and the
    scrub's failure is an error of its own at `telemetry:scrub`, `SCRUB_FAILED`, once,
    `_scrubbed`), and, only while sending is on, a scrubbed event in
    `LADO_HOME/telemetry/outbox/` (`scrub`: types, LADO's own frames as
    `lado/<file>:<function>:<line>`, others `<external>`, `where`, provider, `fingerprint`;
    never a text, path or name), at most `OUTBOX_MAX` (200), further ones counted in
    `dropped` (at most `DROPPED_MAX`). `where`: `cli:<command>[ <sub>]` (`cli._where`),
    `hook:<neutral event, else native>`, `mcp:<tool>` (`mcp_server._Server.call_tool` on
    the SDK's `UnexpectedToolError`), `loop` (`loop.RepeatedErrors`, once per new error;
    the feed's `server:feed`, never for a missing tmux, `tmux.TmuxMissing`), `server:<route template>` (`app.py`'s handler of
    `Exception`, the 500 as before; the core's refusals, `runtime.REFUSALS`, are a 400 of
    their own handler and journal nothing), `server:start` (a refused start of a server started
    in the background) and `server:died` (`server/run.running`). `bounded_append` writes `errors.jsonl`, `hooks.log`
    and `loop.log` (renamed to `<name>.1` over `JOURNAL_MAX`, 1 MiB); the lock's holder bounds
    `server.log` at its start with `trim`, and `trim` (copy, then truncate in place:
    the server's output has `O_APPEND`) while it runs (`server/run.housekeeping`, at its
    start and every `KICK_EVERY`). `state()` is a `State`: the stored choice
    (`telemetry/consent.json`, `choose`, `FIELDS_VERSION`), `off_by` (`DO_NOT_TRACK` set
    but `0` or empty, `LADO_TELEMETRY=0`), `endpoint` (`PROJECT_TOKEN`, or
    `LADO_TELEMETRY_URL` with `TEST_TOKEN`); `on`, `ask`, `chosen`, `new_fields` (of
    `FIELDS`, which docs/telemetry.md lists, a test keeps both the same). `kick` (cheap, no
    network, never raises) starts a detached `lado telemetry send` when sending is on,
    something is due (no report in `REPORT_EVERY`, or a queued error) and no try in
    `RETRY_AFTER`: `cli.main` after every command but `hook`, `mcp`, `loop`, `telemetry
    send`, `update` (which starts nothing after its installer), `stats` (which promises to
    send nothing), `server` while it serves
    (it kicks in its housekeeping; one at its exit could make LADO_HOME again after an
    uninstall stopped it; `server stop` kicks) and `uninstall` (which also records no
    error: either would make the deleted LADO_HOME again), `doctor` included;
    the session loop every `KICK_EVERY`; the UI server's housekeeping. A hook only
    queues. `sender_ended` waits for that lock (`lado uninstall`, before it deletes
    LADO_HOME). `send` (a flock, `send.lock`; a second one exits) is the only code that goes to
    the network: `_build` (`_expire` drops errors older than `OUTBOX_MAX_AGE`; `report`
    counted from lado.db's `usage` table by `state.usage_counts` from the last report,
    so a forgotten session still counts, at most
    `REPORT_MAX_WINDOW` back, never stored; `_groups`, PostHog's `$exception` per
    fingerprint), `_post` within `SEND_TIMEOUT` per operation, the whole try within
    `SEND_DEADLINE` (`_deadline`, SIGALRM: DNS too; `_Deadline` is a `BaseException`, so
    no `except Exception` of the build swallows it; the agent CLIs' `--version`, in
    daemon threads, get `PROVIDERS_WAIT` of it and are killed by their own timeout then,
    `doctor.provider_status(..., timeout)`, as nothing kills them after the sender ends),
    silent; a try with nothing to post leaves
    `sent.json` as it was; a failure keeps everything and
    its reason in `telemetry/sent.json` (`last_sent`, `status_lines`), a 2xx removes only
    the files it sent; the sender's own bug is `_journal_only`. `preview` is what `lado
    telemetry show` and `GET /api/telemetry/preview` show. `ask_if_needed` is the question
    of `lado start` and `lado ui` (both ttys, not in an agent).
  - `self_update.py`: `lado update` for the CLI and the UI alike (`cli.cmd_update` only
    asks and prints). `refusal` is the one answer to "can this LADO update itself now"
    (inside an agent, in a container, an update running, no installer, in that order), the
    CLI's and the API's `can_update`; the CLI and `POST /api/update` refuse a container's at
    once, stopping nothing and before PyPI (the container's main process is the UI server,
    whose stop would end it), with the reason alone: no command (the API's `by_hand` is
    empty there).
    `plan` is what an update would do (the sessions `runtime.session_status` says run, also
    with the loop down, those whose tmux is gone, the UI server; `print_plan`,
    `print_by_hand`, the API's `UpdatePlan`). `Plan.by_hand`, the one list of commands by
    hand for the CLI and the API, paths shell-quoted: the install line by the prefix's
    files (its `bin/pip`; else `uv tool install` with `UV_TOOL_DIR`, the prefix's parent,
    and `UV_TOOL_BIN_DIR` from the receipt's install-path, `update.uv_bin_dir`; else `pipx
    install --force` with `PIPX_HOME` for a prefix `<home>/venvs/<name>`; else a comment
    that LADO does not know the installer), and with `restore` the copy's
    `rm -f … && cp …` into `lado.db` after it, paths absolute, and `lado start` only for the sessions
    the copy has. `run` holds an exclusive flock on
    `LADO_HOME/update.lock` (its pid in it; `take_lock`, which `lado uninstall` takes too)
    for the whole update, so a second one, from the CLI or the UI, is refused at once; only
    then it truncates `LADO_HOME/update.log` (mode
    600), where each line it says and the output of each command it runs go too, the UI's
    login token cut out (`lado ui` prints its link), and writes the result `running` (mode
    600 too). A look at the lock (`running_pid`, `refusal`) takes it shared, so two looks
    at once never see each other as an update. It writes update.json, stops
    each session with `runtime.stop_session` and waits for its loop's lock
    (`loop.wait_stopped`; one that does not end stops the update before the installer, and
    the sessions are resumed), stops the server, reads lado.db's schema (it keeps no copy of
    lado.db of its own and writes nothing in `LADO_HOME/backups/`: the copy it relies on is
    the migration's `lado.db.schema-<N>`), runs the installer, checks
    `<prefix>/bin/lado --version`, for a plan with a `Restore` puts that copy back
    (`restore`, then the schema checked; a failure rolls back with lado.db as it was) and
    resumes only the sessions the copy has, with that binary's commands (`lado start <repo>
    --name <s> --no-attach --wait-for-login`, the hidden flag of LADO's own resume, whose
    supervisor waits for a missing login where a resume by hand is refused (LAD-163; left
    out on an update to a LADO before 0.44, `WAIT_FOR_LOGIN_SINCE`, whose argparse refuses
    it; a LADO before 0.44 that updates runs its own `_resume` without it, so a session
    whose login is missing lands in `failed` once), `lado ui --no-open [--host H] --port P`;
    `--host` only for another than 127.0.0.1, which a LADO before 0.20 lacks). It rolls
    back only when the new version itself is bad: a wrong `--version`, or the UI server,
    when one ran before, does not come up on it (`lado ui` fails, or `/api/health` names
    another version). The rollback first looks for the copy it needs: when lado.db's schema
    is newer than before the update, `backups/lado.db.schema-<the schema before>`; without
    it, it changes nothing more (`rollback_failed`, the new version stays installed). Then
    it stops what the new version started, waits for those loops (one that does not end:
    `rollback_failed`, lado.db untouched), reinstalls the old version with the same
    installer and checks its `--version`, only then restores that copy into the live file
    by the backup API, and resumes on the old version. After a downgrade's own restore the
    schema is older than before, so its rollback restores nothing: the version before
    migrates it again. `plan(to, index)` of an older `to` with a lado.db learns the
    release's schema (`update.release_schema`) and, when it is older, builds `Restore`
    (the copy, its schema and time, the planned sessions it lacks, the folders of model
    server keys that stay) that `print_plan` warns of; no such copy, or no schema to learn, is a `runtime.LadoError` before anything
    stops. A session that does not resume is `partial`, never a rollback; a failed
    installer resumes on the old version (`failed`). After the installer the old process
    starts nothing of its own (`providers.lado_command`) and imports nothing more (all its
    imports at its top; a test forbids imports after the installer). update.json is removed
    when every step worked, and by `unfinished` once none of its sessions is stopped; while
    one is, `lado ls` and `lado update` name them with their `lado start`. Each session is
    looked for and stopped on the tmux socket it recorded (`runtime.session_status`,
    `stop_session`), one that recorded none on this process's (the plan says so then); it
    resumes there too: `_resume` runs each session's `lado start` with the recorded socket
    as `LADO_TMUX_SOCKET` (`command`'s `env`), which every LADO version reads, so the
    rollback and an update to an older LADO resume it in place, with the updater's
    environment as it is beside that, so each release runs the session by its own rules; the
    UI server's `lado ui` first on a release from `SERVER_DEFAULT_SINCE` (0.52.0rc1) on, or
    this LADO itself, after the sessions on an older one (`_server_first`, by the version).
    Nothing it prints names how agents reach LADO. Its `lado ui` and `lado start` run with `LADO_STARTED_BY=update`
    (`_env`), so a server they start says `started by update` (`server_start.started_by`).
    Every resume command it
    prints (the failed resume, `Plan.by_hand`, a session whose tmux is gone, also in the
    UI's plan, `server/models.py`'s `gone`, `unfinished`, the result's `sessions_failed`) is
    `runtime.resume_command`: `LADO_TMUX_SOCKET=<sock> `
    first when the socket is not this process's.
    `start_detached` is the UI's way:
    `lado update --yes <to> --id <id>` of this LADO in its own process group, its lines only
    in update.log (`--id`, hidden from the help); one that ends before it starts writes a
    `failed` result of its id with no log (`not_started`), unless another update holds the
    lock, so the page waiting for that id learns why.
  - `uninstall.py`: `lado uninstall` (`cli.cmd_uninstall` only refuses inside an agent,
    asks and prints; `main` runs it without `migrate_if_safe`). A `LADO_HOME` that is not
    there is never made (`state.home_path`; `state.home` makes it): only the program is
    left to remove. `plan` reads only: it
    refuses while an update runs and on a newer `lado.db`, reads the sessions of an older
    one read-only (`name`, `repo`, `stopped_at` when there), judges each worktree under
    `.lado/worktrees/<session>/` and branch `lado/<session>/*` of their repositories by
    finish's rule (`GitWorkspace.work_state`, `runtime.keeps_work`), and guards `LADO_HOME`
    (deleted only when it is `~/.lado` by real path or holds `lado.db`, never `/`, the home
    folder or above it; such a folder is never walked). `run` holds the update's lock
    (`self_update.take_lock`), stops the UI server, `runtime.stop_all` (which migrates an
    older `lado.db`), waits for each loop, then for the process of each tmux pane those
    sessions had (`tmux.pane_pids`, taken before the stop; up to `AGENTS_TIMEOUT`, 10 s for
    all, a zombie counting as ended, as `ps -o stat=` tells: an agent's session-end hook
    would make `LADO_HOME` again), each of which that does not end stops it before any
    repository or file, an agent's process with its `kill <pid>`; closes the viewers and kills LADO's tmux server when no session is
    left on its socket (`tmux.kill_server`); then judges the work again, removes what
    goes (`GitWorkspace.remove_work`), drops `.lado/worktrees`, the exclude line
    (`GitWorkspace.include_worktrees`) and an empty `.lado/` once no worktree is left, deletes
    `LADO_HOME`, and, for the default home only, runs `update.remover` last through
    `self_update.command`; after it nothing is imported (a test forbids it). Output on
    stdout only, no log; exit 0 when each step of the plan was done. `--keep-data` stops
    and removes the program only.
  - `trusted_git.py`: every git command LADO runs in a session's repository, an agent's
    worktree or a run's worktree (docs/design/agents.md, "LADO's own git"): `argv` with the
    fixed overrides (`FIXED`), `run` that picks the way by the command (a content command,
    `status`, `reset`, `worktree remove`, on a common folder made for the call with a config
    of `ALLOW`'s keys; an unknown command `ValueError`), `status` with each checked-out
    submodule asked on its own, `add_worktree` (`--no-checkout`, then `reset --hard`).
    Standard library only; only `git_workspace.py` imports it.
  - `git_workspace.py`: `GitWorkspace`, the one interface of the core's git
    (docs/design/agents.md, "LADO's own git"), an abstract base class whose operations
    return parsed values and frozen records (`WorkState`, `Commit`, `WorktreeEntry`, `Top`,
    `Leftover`; a path git printed a `ReportedPath`), and `LocalGitWorkspace` on
    `trusted_git`. Its `root` and every folder its verbs name (`add_worktree`,
    `remove_worktree`, `gone`, `tip`, `work_state`, `has_changes`, `detached_commits`,
    `remove_work`) are handles of its place (`places.py`); `LocalGitWorkspace` refuses a
    plain path (`TypeError`) or another place's handle (`ForeignPlace`) by the verb's name
    before git runs, and `handle(reported)` is the only way a `ReportedPath` becomes a
    handle, of the workspace's place. `for_session`, `at` (a handle: a worker's worktree)
    and `local` (a folder of this machine of no session) get one and run no git; `GIT_ENV` is the bound
    environment (`runtime.git_environment`). It keeps the worktree lock (`git worktree`
    commands one at a time per repository, under an exclusive lock of a file under
    `LADO_HOME/locks/worktrees/` named by the sha256 of the common directory's real path,
    `WORKTREE_WAIT` seconds, then refused naming the repository), the exclude line of
    `.lado/worktrees/` in the common folder's `info/exclude`, `GitFailed` (git's stderr and
    result) and `no_git` (a missing git's `FolderProblem` with its hint). At its top it
    imports only the standard library, `errors`, `places` and `trusted_git`, so the
    providers import it without the core.
  - `places.py`: where the core's paths of agents and runs are: `Place` (a name; `LOCAL`,
    this machine, the only one today), `Handle(place, path)` (an absolute `PurePosixPath`
    at the place; `/` joins relative parts and refuses `..` or an absolute part;
    `local_path()` is the path here, `ForeignPlace` for another place) and `served(verb,
    handle, place)`, the seams' check (`TypeError` for a non-handle, `ForeignPlace` for
    another place, each naming the verb). Handles are made here only: `of(sess)` is a
    session's place (`LOCAL` for every session; nothing is stored), `repo`, `worktree`,
    `run_worktree`, `agent_folder` make them from the records, and `local(path)` for a
    folder of this machine of no session. The rows keep the path's text
    (`str(handle.path)`), the same as before handles. `tests/test_place_handles.py` keeps
    handles made only here, resolved only in the seams' local implementations,
    `places.local` on its allow-list, and no stored path or `str(...)`/`Path(...)` passed
    to a seam verb. At its top it imports only the standard library and `errors`.
  - `errors.py`: `LadoError`, `FolderProblem` and `Hint`, below the core so
    `git_workspace` raises the classes `runtime` re-exports (the journal still names them
    `lado.runtime.*`); and the neutral errors of every execution backend, `ExecutionError`
    (a `RuntimeError`, no `LadoError`: a backend's failure is no refusal of the core) and
    its `ProgramMissing` (the backend's program cannot run at all), which tmux's errors
    subclass.
  - `runtime.py`: starts agents in tmux (worker = own git worktree and branch) and delivers
    messages to them. `REFUSALS` is the one list of the core's refusals (a `LadoError`, an
    `ArtifactError`, a `KitError`, a missing tmux) and `refusal_reason` their text (the
    message, then each note), for the UI server, the MCP tools and the CLI. A new session or worker of a CLI that needs a login and has none is
    refused first (`check_login`, `NotLoggedIn`), in `agents_env(agent_layers(project), agent_cli)`, the environment the agent starts from; a resumed agent
    waits for it instead (`_held_for_login`). `check_new_session` is every check of a new
    session that needs no repository (the kits not empty, a folder of LADO's projects/
    without a project, the name, the title, a taken name, who signs its agents' commits
    (`check_author`: `commit_authors.in_effect` with the project and, for a clone not made, its
    URL as a remote; nobody: `NoAuthor`, `NO_AUTHOR` with `AUTHOR_HINT`; asked by a resume
    too, after the folder and before the provider: a resume by hand lets the refusal through,
    LADO's own (`wait_for_login` or `AT_START`, the test the login's check shares) goes on
    with `UNSIGNED_RESUME` in its warnings and loop.log and queues LADO's message
    `UNSIGNED_SUMMARY` to the supervisor after `runs.resume`'s, before the human's),
    the provider, the permission mode, `kits.resolve`, the kits' commands and, while a git
    server is saved, the agents' git of 2.31 or newer (`_check_commands`), the model, the
    login), for a folder that may not exist yet; it returns a `NewSession`, which
    `start_session` goes on with, and a fresh start, a set-up and `lado start <git-url>`
    call it before they change the disk (openspec change scratch-checks-first). Whether a folder can hold a session is `check_repo` (its repository's
    root, or why not: a `FolderProblem`, a `LadoError` with a `kind`, `missing`,
    `not_folder`, `no_git`, `git_broken`, `not_repo`, `git_refused`, `no_commits`, the
    first that holds in that order, and a `Hint`, a sentence and one command, for `no_git`,
    `git_broken`, `not_repo` and `no_commits`, by `platform.system()`; the CLI prints it on
    the line after the reason, the UI's folder check gives both), asked by `start_session`
    and the UI's folder check. `not_repo` is only git's own "not a git repository" (its
    `rev-parse` runs with `LC_ALL=C`); another failure is `git_refused` with git's line.
    `outside_workspace` (`OUTSIDE_WORKSPACE`) is the one rule of the warning for a session
    folder outside the workspace (`projects.workspace`) in LADO's container (`update.in_container`; the host sees only
    that folder), by real paths, never a refusal and none outside a container: the UI's
    folder check (`FolderInfo.warning`), the clone's target (`CloneTarget.warning`) and
    `start_session`'s warnings, new and resumed. `git_version` (`git --version` on the PATH of the environment given, else this process's, no cache) is the one look at
    whether git runs, also `lado doctor`'s and the System panel's; `check_repo` runs it
    and its `rev-parse` on the environment bound for LADO's git (`git_environment`: a
    `start_session` in `lado server` acting for its caller), else the process's; the
    workspace's operations (`git_workspace`) and `gitcache._git` turn a git that cannot run
    into their usual errors (the text of a missing one is `gitcache.not_found`), and
    `providers/gitpaths` reads it as outside git. A remote reaches the API only through
    `public_remote` (no userinfo but an ssh:// user; the scp form and a local path as they
    are). All of the core's git is asked of a `GitWorkspace` (`git_workspace.py`), whose
    `git worktree` commands run one at a time per repository under its worktree lock.
    `start_session(resume=...)` takes what
    the caller means: `False` a new session (`SessionExists`, with that session's status
    and folder, when the name is taken), `True` a resume (`NoSuchSession` for an unknown
    name), `None` either, as `lado start`; `first` (a `FirstInput`, only with
    `resume=False`) copies its records into the new session (`artifacts.copy_record`) and
    queues the supervisor's first message from `lado` with the copies attached, the copies
    undone with the session; `prompt` (`check_prompt`, refused before anything changes),
    for a new session and a resume alike, queues the human's first message after LADO's
    (docs/design/agents.md). `start_approved_session` is the supervisor's
    `start_session` tool (docs/cli.md, Supervisor-started sessions). No provider is the default: a new session
    without one takes `suggested_provider(repo, installed)`, a `Suggestion` (provider and
    reason, `LAST_SESSION`, `LAST_ANY` or `ONLY_INSTALLED`; `line()` is what `lado start`
    prints as `provider: ...`): the provider of the folder's last session
    (`state.last_session`) if `installed`, else that of the latest started session of any
    folder (`state.sessions_by_start`) if installed, else the only one installed, else
    none, and the start refuses with the
    installed ones and `--provider NAME`, or every install hint when none is. `installed`
    is the caller's `shutil.which` (never `--version`): for that choice `start_session`
    resolves the agents' environment first and looks on its PATH (a provider given or
    stored, and its permission mode, are checked before the login shell runs); the UI's
    folder check looks on the server's. A resume keeps its stored provider. The commands
    the session's kits expect are looked for on the agents' PATH by `_check_commands` in
    `start_session` (new and resumed) and `spawn_worker`, after the agents' environment is
    resolved and before anything changes; a missing one refuses the launch
    (`kits.commands_error`). An agent's launch: `_spec` (its MCP servers naming
    `base.LADO`), `_launch_command` (`base.prepare`, the
    bundle) and `_before_window` (`Provider.materialize`, then the login hold and the window
    command on the materialized `Launch`). `stop_preview` and `forget_preview` say what a
    stop or forget would do now, refused alike; `stop_session` and `forget_session` use
    them. So does `finish_worker` with `finish_preview`, which goes by `work_state`: where
    a worker's branch stands against the repo's current branch and what its worktree has
    not committed (the UI's Agents tab shows both). In `lado server` (`agent_env.acting`)
    `finish_worker` first binds the session's agents' environment for LADO's git
    (`git_environment`, a context variable `_run_git` reads when given no environment),
    resolved once, so a session without the record is refused before anything changes. A
    worker is finished by one call at a time, whichever process makes it (`_finishing`: an
    exclusive `flock` of `LADO_HOME/locks/finish/<session>/<worker>`, which `forget_session`
    removes): another while its finish runs is refused before anything else is read.
    `acting_for_session` runs an action of the UI for a session as an agent's call is run:
    its socket and timings bound, its agents' environment resolved from its record when
    the action needs it (`lado server`'s own for an `inherit` session).
    `acting_layers` does the same for a `spawn_worker` or `start_session` call (`mcp_server`
    opens it): the layers resolved once, bound for the starts (`_bound_layers`, which
    `agent_layers` returns for that project) and for git (`git_environment` takes them, the
    run's worktree restored too). While acting, `recorded_environment` records the bound
    record's values and socket, never the process's, so a session `start_session` starts
    in the server takes its caller's record. A session is started by one call at a time in
    the process (`_sessions_starting`, under `_sessions_starting_lock`: `start_session`
    claims its name, `claiming_session` the tool's before its resolve, the start in it
    taking it as its own; refused with `SESSION_STARTING`). A worker name is started by one call at a time
    (`_starting`, under `_starting_lock`; `_claim` for a given name, refused before the start
    reads anything (in `lado server` after `acting_layers`'s resolve), `_claim_next` for the next free one), and a given name whose branch a start cut
    before its row left is cleared when it holds no work, else refused (`_clear_leftover`,
    `GitWorkspace.leftover`). A start or spawn that fails is undone
    step by step (`_undo`: the session stored or the worker added, its window, config,
    worktree and branch): every step runs, also after one that fails, the cause stays the
    error raised, and a step that fails is noted on it (`__notes__`; the CLI and the MCP
    tools print the notes after the error) and written to `LADO_HOME/loop.log`
    (`loop.log`).
  - `clone.py`: a repository from its git URL (openspec change clone-from-url), for `lado
    start <git-url>` and the UI server's clone jobs alike, which print only what it says:
    `is_url` (`https://`, `http://`, `ssh://`, `git://`, `file://`, or the scp form only
    with a user; anything else, `/srv/app.git` too, is a folder), `Address` (host and path
    by which two URLs are `same_repo`; scheme, user and port aside; local ones by real
    path), `default_folder` (`projects.workspace()`/<repo>), `check_target` (a
    `Target`: `new`, `empty`, `same_repo`, `other_repo` with a free `<parent>/<owner>-<repo>`
    beside it, `not_empty`, `not_folder`; only `CAN_CLONE` lets a clone start, and LADO
    changes nothing in a folder of another state: no clone over it, no fetch, no branch
    switch), `list_branches` (one `git ls-remote --symref`, within `LIST_TIMEOUT`; a
    `Remote`, its default branch first) and `clone` (one branch, into a temporary folder
    `.<name>.clone-<random>` beside the target, renamed onto a missing or empty target only
    once git succeeded; a cancel, a failure or an exception, Ctrl-C too, ends git's process
    group, SIGTERM then SIGKILL after `STOP_WAIT`, and removes the temporary folder;
    `Progress` from git's `\r` lines). Each git process of a listing or a clone runs with
    no terminal and no prompt (`start_new_session`, stdin closed, `gitcache.NO_PROMPT`:
    `GIT_TERMINAL_PROMPT=0`, `GIT_ASKPASS` empty, `SSH_ASKPASS_REQUIRE=never`, `GCM_INTERACTIVE=never`,
    `LC_ALL=C`), in the environment of LADO's own git (`_environment`:
    `agent_env.for_git`, with `project_secrets.layer` of the `project` that
    `list_branches` and `clone` take for a clone into it): a missing credential is a
    failure, never a wait; LADO uses the access the machine, the outside folder and the
    project give and keeps no password or token. A failure is a `CloneError` (a `LadoError`
    with `kind` and a `runtime.Hint`) by git's words, `KINDS`, the first that matches
    (`failure`: `cannot read|clone <url>: <reason> (<git's line>)`; git's 403 is
    `access_denied`. An access failure (`ACCESS_KINDS`) of the saved git server git took the
    token of (`git_servers.server_for`, the scheme the URL's) names it by its host and port and
    hints, a step a line (`runtime.Hint.more`), `lado git-server check` and the token's
    replace; one of an unsaved http(s) host, github.com's included, hints `lado git-server add`
    (not for `not_found`, nor for a host saved under another scheme or port); the error's
    `server` (`ServerWay`: `check` or `add`, the host, the address, the UI's sentence) is the
    API's `CloneRefused.git_server`. In LADO's container (`update.in_container`), which has
    no ssh, an ssh kind (`SSH_KINDS`) of an ssh address is `_container_ssh`'s: `git@<host>`
    on port 22 of a host no server is saved for, `no ssh key for <host>` with the `add` hint
    and way of `https://<host>`; any other, `clone by the repository's https address`, no
    hint. The saved servers are read only at this LADO's schema,
    never made or migrated; `explain` tells gitcache's failures by the same kinds on one line),
    a URL in any text only
    through `runtime.public_remote`; git missing or not running is LAD-5's `no_git` /
    `git_broken`, a folder LADO may not look at or write in `no_access`, a URL that names
    no repository (no default folder) `no_repo_name`. `ABANDONED` and `KEPT` are the server's clone jobs' times.
    `check_target` and `clone` take a `project`: a folder directly in that project's folder
    (`projects.adds_to`) is then no `in_project`, as `projects.add_clone` adds a repository.
  - `scratch.py`: a session from scratch (openspec change start-from-scratch), for `lado
    start --new`, the UI server's From scratch and `lado doctor` alike, which print only
    what it says. `names` (the text trimmed; refused empty, over `runtime.MAX_TITLE`, with
    a hidden character, or with no Latin letter or digit left for a folder; Cyrillic by
    the one table `CYRILLIC`, Latin letters without accents by NFKD, then `runtime.slug`;
    the title is the text unless it is the name), `default_folder` (`projects.workspace()
    /<name>`), `check_target` (a `Target`: `new`, `empty` with nothing but `FINDER`'s
    `.DS_Store`, `inside_repo` with the repository's root, `not_empty`, `not_folder`; the
    path's nearest existing folder decides for a new path; only `CAN_START` lets a fresh
    start go on; `make` refuses each other state with its hint: LAD-5's `NOT_REPO_HINT` for
    files, `lado start <root>` inside a repository), `author` (the author in effect where
    the folder would be, `commit_authors.in_effect` with the project for a project's
    repository), `author_problem` (nobody: a refusal with runtime's `NO_AUTHOR` and `AUTHOR_HINT`, Settings
    → Git servers and `lado git-server author`, in LADO's container too), `author_options`
    (`-c user.name`/`-c user.email` for a project's or LADO's author; nothing for git's own), `check` (the name as
    `runtime.check_name`, the target, the author: `make`'s refusals, making nothing) and
    `make` (`check` again, then the folders, `git init`, the branch of
    `init.defaultBranch` else `main` by `symbolic-ref`, one empty commit `Start from
    scratch` with no signing, no hooks (`core.hooksPath` to the null device and
    `--no-verify`), no prompt and stdin closed; a failed step removes the folders it made,
    or the `.git` of an empty folder it was given; it returns a `Made`, the root and the
    topmost folder it created). `remove_unused` undoes a `Made` after a start refused late,
    only while the root holds nothing but `.git` and `.DS_Store`, its history is the one
    commit, `git status` sees no change, no session has the folder and each folder created
    above holds only the next one; otherwise it keeps all. A refusal is a `ScratchError` (a
    `LadoError` with `kind` and a `runtime.Hint`); git missing is LAD-5's `no_git`.
    `check_target` and `make` take a `project` as `clone`'s do (`projects.add_new`); `make`
    then asks no session's name, as it makes no session.
  - `setup.py`: a plain folder of files set up for a session (openspec change
    new-session-window, capability folder-setup), for the UI server's New session window.
    `preview` changes nothing: first the `home` refusal by the path alone (the home folder,
    `/`, the workspace or a folder holding it, by real path), then git itself lists what `git
    add -A` would take (`ls-files --others --exclude-standard -z` against a temporary bare git
    folder, read as a stream and stopped past `MAX_FILES` or `MAX_BYTES`: `too_big` with the
    count so far; git's warning about a folder it cannot read is `unreadable` with its line),
    so the preview and the commit cannot disagree; of the listed, a name of `SECRETS` is left
    out as `secret`, a file over `MAX_FILE` as `large`, a nested repository (git's `dir/`) as
    `repository`; a left-out name with a line break or bytes that are no UTF-8 refuses the
    folder (`odd_name`), and a refused preview lists nothing left out. `command` is the same
    by hand, each left-out path's `shell_line` (its `.gitignore` line, `ignore_line`:
    anchored, git's pattern characters escaped, quoted by `shlex.quote`; the server gives it
    per path, so the window quotes nothing), then `MAKE` (`NOT_REPO_HINT`'s command). `make`
    checks again (git's author by `scratch.author_problem`,
    a folder outside git, the preview's refusal, `include` naming only files left out), then
    appends the left-out paths not included to `.gitignore`, `git init`, the branch as
    `scratch.make`, `git add -A` and one commit `First commit` with no signing and no hooks;
    a failed step removes the `.git` it made and puts `.gitignore` back byte for byte (or
    removes it): a `SetupError` `git_failed` with git's line.
  - `projects.py`: the workspace and the projects in it (openspec change projects-in-core;
    the model: [projects.md](projects.md)), for `lado project` and `lado doctor`, which
    print only what it says. `workspace` is the one answer to where LADO keeps code:
    `LADO_REPOS` (`WORKSPACE_VAR`) when it is absolute after `~`, else `~/workspace`
    (`DEFAULT_WORKSPACE`), read at each call (`agent_env.setting`: a session's recorded
    one while a call in `lado server` acts for it), never None and never made by asking;
    `workspace_source` says `LADO_REPOS`, `default` or `ignored`; `workspace_problem` the
    one probe of an existing workspace (doctor's line, `create`'s refusal). A project is a
    row of lado.db's `projects` (schema 32: `id`, `title`, `created_at`; `state.creating_project`
    adds one in a transaction around its folder's mkdir, beside get, list, title and delete;
    from schema 33 a session refers to its project, `sessions.project`, set at its start and
    never changed, `state.project_sessions`); its folder
    is `folder(id)`, `<workspace>/projects/<id>`, stored nowhere. `check_id` (`ID`,
    `MAX_ID`), titles by `runtime.check_title`, `owned_by_human` (a `projects/` with visible
    entries and no project's folder among them, from the disk and lado.db: no marker file),
    `foreign`, `check_new` (what `create` refuses of an id before it makes anything: id,
    workspace, a taken id, a folder by `lexists`, a left data folder, the human's
    `projects/`; it makes nothing, a lado.db neither, so New project of the UI asks it as
    the human types), `create` (id, title, `check_new`, then record and mkdir in one
    transaction), `suggest_id` (New project's id of a title: `scratch.names`, `_` made `-`,
    cut to `MAX_ID`), `rename`, `listed` and `get`.
    `unpushed` lists, per git repository directly in a project folder and per worktree of
    one, uncommitted changes and branches with no upstream, a gone one or commits ahead
    (git with `clone.NO_PROMPT` and `GIT_TIMEOUT`, no network; a folder it cannot list is
    the line `the project's folder: could not check: <reason>`; a project folder that is
    a repository does not count the repositories in it as its changes). `deletion(id)` is
    the one preview of a delete (`Deletion`: the folder's kind `folder`, `link` with its
    target or `missing`, the sessions forgotten with their open runs and project, the
    unpushed lines of a real folder only, the names of the variables and secrets), which
    the CLI prints and the server's `GET /api/projects/{id}/deletion` answers; it refuses
    while a session of the project, or, in a real folder, any session whose folder is
    inside it by real path, is not stopped, and forgets the project's sessions and the
    stopped ones without a project in its real folder; nothing is matched through a link
    (openspec change project-delete). `delete` acts on it: it refuses without `yes` saying
    what goes by the kind, unlinks a folder that is a link, refuses one whose real path is
    not directly in the real `projects/`, removes the rest by `shutil.rmtree` (links inside
    as links), then forgets the sessions (`runtime.forget_session(force=True)`), then the
    data folder and the record; a folder not removed whole keeps them, a session not
    forgotten keeps the record. `repositories(id)` reads a project's repositories from the disk
    each time (`Repository`: name, path, branch, remote through `runtime.public_remote`):
    each folder directly in its folder, not hidden, not a link, whose `git rev-parse
    --show-toplevel` is itself; `links(id)` names the links there; `repository(id, name)`
    is a session's folder in a project, refused naming what there is. `lados_folder` is the
    real `projects/` while it is LADO's (a folder, LADO has projects, not the human's own);
    `place(path)` is the project a path is in (a `Place(id, repo)`, `repo` the project's
    repository the path is in or None) by its real path while `projects/` is LADO's, None
    elsewhere and in a folder of `projects/` that is no project's: the refusal's hint and the
    server's `FolderInfo.project` both take it (openspec change new-session-in-project);
    `refusal(path, url=, fresh=)` is the one refusal (`runtime.FolderProblem` of kind
    `in_project`) of a new session without a project inside it, asked by
    `runtime.start_session`, `clone.check_target` (with its `url`), `scratch.check_target`
    and the server's folder check (`fresh`); its hint is the session's for a repository of
    the project, `lado project repo add` for a clone's or fresh start's new folder directly
    in the project's folder with a good name, else `lado project show` (openspec change
    project-repositories). A project's repositories are added and removed there too:
    `check_repo_name` (`REPO_NAME`, `MAX_REPO_NAME`), `new_repo_folder` (the known project,
    its folder, its own, the name, no entry of that name by `lexists`), `_own_folder` (the
    project's folder is no link and its real path is `<real projects/>/<id>`: asked by the
    add, `adds_to` and `removal`, so a link to another project's folder adds or removes
    nothing there), `adds_to` (a path directly in the project's own folder, by real paths:
    the one place `clone.clone` and `scratch.make` with `project` go past `refusal`), `add_clone` and `add_new` (through those two, so a
    failed or cancelled clone leaves nothing), `removal` (a `Removal`: a repository, with
    the project's stopped sessions in it and its `_checkout_lines`, the per-repository body
    of `unpushed`, or a link; refused while any session works in it by real path, for a
    name no visible entry has, `NoSuchRepository`, and for an entry that is neither) and
    `remove_repo` (refuses without `yes`; a link unlinked; a repository's real path must be
    directly in the project folder's; `rmtree`,
    then `runtime.forget_session(force=True)` for its sessions). A project's plain
    variables (openspec change project-variables): lado.db's `project_variables` (schema 34,
    `state.project_variables`, `set_project_variable`, `unset_project_variable`; gone with
    the project by `ON DELETE CASCADE`); `check_name` is the one name rule of both kinds
    (`agent_env.VARIABLE_NAME`; `RESERVED_NAMES`, the outside folder's `agent_env.RESERVED`
    and `providers.base.CLI_VARIABLES`, plus any `LADO_*`), `check_variable` adds a plain
    variable's (`SECRET_WORDS` as substrings in any case) and the value's
    (`agent_env.MAX_VALUE` bytes of UTF-8 text without NUL), `check_secret` the value's and
    no empty one; `set_variable` and `unset_variable` (no name rule, `NoSuchVariable`) answer
    `running`, the project's sessions not stopped. `overrides(id)` is the one answer to which
    of a project's names the outside folder gives too (a secret its agents do not get
    overrides nothing), for `lado doctor` and the project's page, never a value. Its secrets (openspec change
    project-secrets) are files of `lado.project_secrets`: `set_secret`, `secrets` (names
    only), `unset_secret` (the server's, by kind) and `unset` (the CLI's, either kind); one
    value per name across the two stores (`_held`: refused with the `unset` hint). `create`
    refuses an id whose data folder `<LADO_HOME>/projects/<id>` is left; `delete` asks
    `project_secrets.check_removable` before it removes anything and `remove_all` after the
    sessions, the record last. A refusal is a `ProjectError` (`NoSuchProject` for an unknown
    id), a `runtime.LadoError`; no refusal holds a secret's value.
  - `project_secrets.py`: a project's secrets, one file per secret in
    `<LADO_HOME>/projects/<id>/secrets/` (`data_folder`, `folder`); the one module that writes
    and removes them, so a review reads the step's security code whole. Every folder from
    `<LADO_HOME>/projects` down is opened relative to the one above with `O_NOFOLLOW`
    (`_chain`, `open_chain`): a link on the way is `LinkRefused`, never followed; `LADO_HOME`
    itself may be a link. Its writer and remover of a folder (`write_at`, `remove_at`) also
    keep LADO's secrets and a model server's key file (`model_settings.py`). `write` makes missing folders and `fchmod`s each 700, writes `.<name>.<random>.tmp`
    (600, `O_EXCL | O_NOFOLLOW`) with the value's `stored` form (one line break more when it
    ends in one, which the reader drops), `fsync`s, renames it over the name and `fsync`s
    the folder; `held` says a name is taken by any entry of the folder; a secret's file is a
    variable name only (`_is_name`), so `write` refuses any other name and `remove` and
    `held` find none: no path (`..`, `/`) leads out of the folder, and no file being
    written is removed;
    a failure removes the temporary file and keeps the old value. `remove`, `check_removable`
    (no link on the way or anywhere in the data folder) and `remove_all` (by `dir_fd`). `read`
    is `agent_env.read_folder(own=reserved)`; `layer`, the project's plain variables with
    its secrets over them, is what a launch (`runtime.agent_layers`) and a clone into the
    project (`clone`) get, its one builder; `unused` is what it does
    not give, by name with why (None for the folder), its values left inside, for `lado
    doctor` and the project's page; `names` lists without opening a file
    (`agent_env.check_entry`), a file of a loose mode too, which a replace mends. The same
    store keeps LADO's secrets in `<LADO_HOME>/secrets/` (`write_lado`, `remove_lado`,
    `read_lado`, `lado_names`, `lado_folder`; `_open_chain` over the folder's parts): the
    agent CLIs' login variables the human sets in Settings (lado.logins checks the names).
  - `logins.py`: the agent CLIs' logins (docs/design/ui.md, Agent CLIs):
    `refusal` is why a new session or worker (`SESSION`, `WORKER`) of a CLI that needs a
    login there (`Provider.needs_login(env)`) and has none is not started
    (lado.runtime.check_login raises it), `wait_reason` why a resumed agent waits;
    `read` asks a provider's `login_status` and `needs_login` (`Login.needs_login`) in the environment its agents get without a
    project (`environment(provider, layers)`: the login taken whole from one layer), says
    the layer that gives the login (`layer`, by the same rule: LADO's secret, the outside
    folder, the login shell) and where it comes from in words (`Login.where`: that layer,
    else the CLI's own file in the provider's words, `LoginStatus.file_words`; the page's
    state line and `lado doctor`'s), and names the live agents that wait for it and that run
    (`agents`, by `wait_reason`, the one text of that wait) and the projects with a login
    variable of their own; `check_secret` the only names and values LADO's secrets take.
    The login windows: `open_window` (a tmux
    session `lado-login-<provider>` with the labels `@lado-login`, `@lado-home`,
    `@lado-login-action`, running the action's argv under `main` through
    `agent_env.command`; one per
    provider; with `remain-on-exit`, so its pane stays, dead, with its text and exit status
    once the command ends), `close_window`, `windows` (dead ones too), `open_windows` (the
    running ones: a dead window counts as ended, and `open_window` replaces it), `look`
    (for the login socket: the provider's `login_prompt` of the window's text while an
    action that `shows_code` runs; once dead its exit status and last line, `Ended`, read
    before the window is killed: the status from `status_file`, which the window's wrapper
    `main` writes, as tmux may give none under load), and `end_windows`, which `lado stop --all` and the UI server's
    start and stop use, by the labels only. Login windows act on LADO's own tmux server,
    never a session, through `execution`'s host functions (`host_open_window`, ...).
  - `login_wait.py`: the window of an agent whose CLI needs a login and has none (`lado
    login-wait`, hidden): `command` writes the launch file with LADO's and the provider's
    own names, which no layer replaces, the session's project and the login shell's own
    login variables (`shell_login`); `main` polls `login_status` every `logins.POLL`
    seconds with the file layers read anew and the login taken whole from one (`layers`),
    then settles `first_hook_blocker`, logs what it did and execs the CLI; first it checks
    the held agent token (`agent_token.refusal`) and on a refusal starts nothing.
  - `providers/`: agent CLIs behind one interface (`base.py`: `Provider`, `Capabilities`,
    `Launch`, neutral hook events, their classes (`EVENT_CLASSES`, `Provider.events` and
    `event_classes`, `event_class`), `Event.key` for `WAITING` and `RESUMED`, the login's
    questions (`login_status` → `LoginStatus`, by the CLI's own status command through
    `run_status`, with a time limit, unknown with why on any failure, `LoginStatus.choice`
    and `file_words`; `login_actions`, the login windows' commands (OpenCode's, Kilo's;
    none of Claude Code's); `login_question` and `login_choices` (`LoginChoice`: a value of
    one login variable to paste, Claude Code's two); `login_value_problem`, why a pasted
    value cannot be the login (Claude Code's by the prefixes of its token and key, the
    others' none), asked by `logins.check_secret`; `login_variables`, `login_note`,
    `Capabilities.needs_login`), each
    provider parsing its own CLI's output, `model_list` and `model_list_sources` (the files
    and folders its list rests on, which `model_lists.py` stats: OpenCode's and Kilo's config
    folder and files, `auth.json` and the cache's `models.json` by `XDG_*` and `<CLI>_CONFIG`
    / `_CONFIG_DIR`; Codex's `config.toml`, `auth.json`, `models_cache.json`; none of Claude
    Code's), `TOOL_TIMEOUT` (each provider writes it on LADO's own MCP server, in its CLI's
    key:
    [agents.md](agents.md), "LADO's tool timeout"), `CLI_VARIABLES`,
    the names LADO sets for the agent CLIs, reserved from project variables and kept in
    step with every provider's `Launch.env` by a test; each provider's
    `EVENTS` maps its native events, and `parse_event` gets the launch's data
    (`HookLaunch`: its model server and the keys `without_keys` takes out of an error,
    read only when called; `HookLaunch.environment` the agent's own); `claude.py`: Claude Code, its role in `prompt.md` of
    its config folder (`--append-system-prompt-file`), a model server of its start in its own
    `--settings` (`_server_settings`, docs/design/agents.md), its aliases as `reserved_model`;
    `opencode_family.py`: the
    base of OpenCode and its fork Kilo, holding only what is checked on both (each claim
    names the CLI and version), with `opencode_plugin.js`, the plugin that runs LADO's
    hooks, `opencode_tui_plugin.js`, the TUI's own, whose report that the prompt has focus is
    the session start (`tui.json` in the agent's config folder), LADO's words of a turn's
    error (`turn_error`), and one config dict per agent, written to its config folder and passed in the
    environment as that file's text (`config_variable`, the subclass's: `KILO_CONFIG_CONTENT`,
    `OPENCODE_CONFIG_CONTENT`, which win over the repo's own config; `Bundle.file_env`),
    rendered as an `OpenCodeBundle` whose `write_launch` seeds the agent's state folder
    (`seed_state`); `kilo.py`: Kilo CLI and `opencode.py`: OpenCode,
    its subclasses, each with its own `TESTED_VERSION`, config file name, switches and
    permission rules; `codex.py`: Codex CLI, below; `gitpaths.py`: where a folder sits in
    its repository (`git_root`, `main_root`; `folders`, the top, git folder and common one
    by one `rev-parse` as `base.GitFolders`, which `runtime._launch_command` puts in
    `AgentSpec.git` for a render), shared by the providers whose CLI looks a
    folder's trust up by it, on the git environment a call in `lado server` binds,
    `git_workspace.GIT_ENV`, asked through `GitWorkspace.rev_parse_path`). OpenCode and Kilo still read the user's global config and
    global skills (`~/.claude/skills`, `~/.agents/skills`); LADO's keys go on
    top. Codex reads `~/.agents/skills` too, whatever its home. A provider decides the agent's config, its argv and env (and its
    `warnings`, `Launch.warnings`, told whoever starts the agent as a blocker's are) and
    translates its hook events. Every provider (and the tests' fake agents) renders that
    launch as data, `render` (abstract) → `Bundle` (`Text`, `Json` and `Toml` files with
    their modes and the places of LADO's interpreter in them, links, folders made, folders
    and files cleared, the variables of a file's written text, `file_env`, the `Launch`; the
    interpreter as the placeholder `base.LADO`), writing nothing and starting no process,
    and `Provider.materialize` writes it through the provider's `write_launch` (by default
    `base.write`; Codex's takes the place's facts around it, OpenCode's and Kilo's seed the
    agent's state folder after it) and then settles `first_hook_blocker`; `base.prepare`
    refuses a render that gives no bundle (agents.md, "An agent's launch: render and
    materialize").
    `hook_argv`, `hook_command` and `mcp_server` take the interpreter to name (`python`); it gets the agent's environment as `AgentSpec.environ`
    (read only) and, for a kit's MCP server, the names of the variables it reads
    (`McpServer.env_vars`). The config goes in the agent's config folder, `LADO_HOME/agents/<session>/<agent>/`
    (`base.config_path`), which exists only while the agent runs: each launch writes it anew,
    and finishing a worker, an agent's end (`agent_ended`), `lado stop` (also `--all`),
    `lado forget` and a start or resume (what is left of the session's) remove it
    (`base.remove_config_dir`, `remove_session_config_dirs`); nothing of the CLI's own goes
    there but Codex's, whose home it is. `first_hook_blocker(cwd, env)` (a `Blocker`:
    `reason`, `warning`, `note`) says what its CLI will ask the human before any hook (How
    agents talk), after it settled what LADO answers itself (`note`: what it did). Claude
    Code asks whether to trust the folder, read from
    `projects[<folder>].hasTrustDialogAccepted` in its global config
    (`$CLAUDE_CONFIG_DIR/.claude.json` or `~/.claude.json`, an older
    `<config home>/.config.json` first; `_config_path`), by the repo's main root (a
    worktree's main repo) or a folder from `cwd` up to its git root, each by real path; a
    config it cannot read is a `warning`, and the file is left alone. A folder it does not
    trust: LADO sets the flag in the entry of the repo's main root (`_record_trust`; the
    entry's other keys kept, `false` made `true`) and returns the `note` "LADO recorded
    Claude Code's trust in <repo> in <file>"; when that fails (an `OSError`, an entry that
    is not an object), the `reason` with why. Every change of that file goes through
    `edit_config(env, change)`: under an exclusive `flock` on
    `LADO_HOME/claude-config.lock` it reads the file again, gives `change` the parsed object
    (no file: `{}`), writes nothing when `change` changed nothing, else JSON with indent 2
    to `<name>.<random>.tmp` in the target's folder, fsynced, the old mode (a new file 600)
    and `os.replace` (a symlinked config is written through to its target); the temporary
    file goes on any failure; a top level that is not an object is a `ValueError` naming
    the file. The one exception to "Never touch the user's global agent config" (AGENTS.md,
    LAD-106). Codex CLI (`codex.py`; on a model server `_on_server` and `failed_turn`, and
    `turn_open` for every agent, docs/design/agents.md): each
    agent's `CODEX_HOME` is its config folder, with a `config.toml` (mode 600) LADO writes
    with a small TOML writer (`lado/toml_text.py`; a value it cannot write is left out with a
    launch warning), rendered (`CodexProvider.render`, a `CodexBundle`) and written by its
    `write_launch`, which asks the installed Codex for a model server's catalogue, hashes
    LADO's hooks over their written commands and probes the sandbox, at the place the agent
    runs: the role as `developer_instructions` (the base prompt stays), Codex's
    update check, its own subagents of both versions (`features.multi_agent`,
    `features.multi_agent_v2` and `agents.enabled`, the one switch a newer model's metadata
    does not override), analytics and feedback off, its shell
    snapshot off (`features.shell_snapshot`: it writes the agent's whole environment, a
    kit's MCP secrets too, into the home's `shell_snapshots/`), its plugins off
    (`features.plugins`: it would clone OpenAI's catalogue into each new home), its login
    in the file (`cli_auth_credentials_store = "file"`), LADO's
    hooks with their `trusted_hash` (`hook_hash`, Codex's formula, pinned by a test against
    hashes Codex wrote; keyed by the real path of that config.toml), the MCP servers (`lado`
    `required` and its tools approved; each server's `env_vars` names every variable of the
    agent's environment, Codex's own included, as the other CLIs pass them all), a
    permission profile that
    lets the sandbox write the git folders but their hooks and config (else a worker cannot
    commit; not with `bypassPermissions`), and what it carries from the user's own Codex
    config (`CODEX_HOME` of the agent's environment, else `~/.codex`; read, never written;
    one it cannot read is a launch warning): `CARRIED` (model settings; the carried model
    and effort, by the chosen profile before the top level as `_setting` reads them, are the
    agent's with the source `cli-config`, `Launch.model`/`effort`), the `projects`
    entry Codex goes by in the agent's folder, and the user's `hooks.state` entries of the
    repository's own hooks. Codex asks before any hook whether to trust a folder with no
    entry (by the folder, its project root, then its repository's main root, each by real
    path then as spelled; the first entry with a level decides, `untrusted` too) and to
    review the repository's own hooks (`.codex/hooks.json` and `[hooks]` of
    `.codex/config.toml`, the main checkout's in a linked worktree) it has no trust for:
    so without the user's entry LADO trusts the main root, and in a trusted folder it
    trusts the repository's hooks by their hashes (a hook the user disabled stays so);
    `first_hook_blocker` still reads both from the agent's config.toml, for a home LADO did
    not write. Its argv is `codex --no-daemon` (else a background app server outlives the
    agent) with the first lines last. On Linux, in any mode but `bypassPermissions`, the
    launch first asks Codex whether its sandbox starts (`_sandbox_error`: `codex sandbox
    -- true` in the agent's home, folder and environment, after config.toml is written;
    10 s): it needs bubblewrap and a user namespace, which Docker refuses (LAD-151). When
    it cannot start, in LADO's container (`update.in_container`) the agent gets
    `--sandbox danger-full-access` and a config.toml without LADO's permission profile,
    its mode's approvals kept, and a launch warning; on a host it keeps the sandbox, and
    the launch warning says each shell command will ask (docs/install.md). The login
    (`first_hook_blocker`, `_settle_login`): `auth.json` a link to the user's
    (`user-codex-home` in the agent's folder names the user's Codex home), or a file of the
    agent's own with `OPENAI_API_KEY`, whose variable Codex's TUI ignores. `login_status`
    runs `codex login status -c cli_auth_credentials_store="file"` (the store agents use),
    takes `OPENAI_API_KEY` as a
    login without it, and reads a login kept only in the keyring as none, with
    `LoginStatus.keyring` (Settings shows `keyring_note`); `needs_login(env)` follows the
    model provider of the config. Its sheet (`login_choices`): a ChatGPT sign-in code
    (`login_actions`' `codex login --device-auth`, which `shows_code`: `login_prompt`
    reads the link, the code, its expiry and the "Continue only if…" warning from its
    output), `CODEX_ACCESS_TOKEN` or `OPENAI_API_KEY`; `logout` runs `codex logout`. The provider is chosen
    per session (`lado start --provider`) and per worker (`spawn_worker(provider=...)`).
    Each provider lists the `--permission-mode` values it honours (`permission_modes`; the
    CLI help shows them); `lado start` (also a resume) and `spawn_worker` refuse a mode the
    agent's provider does not support, before anything is launched.
  - `execution.py`: where agents run (docs/design/agents.md, "Where agents run: the
    execution backend"): `ExecutionBackend`, the one interface of every action on an
    agent's process (an ABC: a backend lacking a required verb cannot be made; `popup` is
    optional and refused by name, `Unsupported`; `place`, where its agents run;
    `start_host` and `launch` take the working folder as a handle of it, `places.py`, and
    `LocalBackend` refuses anything else by the verb's name before tmux runs),
    `LocalBackend(socket)` on tmux (its place this machine whatever its socket),
    `for_session` (the socket bound for the context when one acts for a session, else the
    session's recorded one) and `local()`, `Viewer` (a terminal's name, attach argv and
    size), the host's own operations (`host_*`: login windows, the uninstall's teardown)
    and names the core uses without naming tmux: `ExecutionError` and `Missing`, the
    neutral classes of `errors.py`, and tmux's `NoSocket`, `SOCKET_VARIABLE`, `socket`,
    `using`, `without_agent_vars`, `clean_env`. No module reaches tmux as
    `execution.tmux` (`tests/test_execution_imports.py`).
  - `tmux.py`: tmux calls, on a private server (`tmux -L lado`; `LADO_TMUX_SOCKET`,
    `VARIABLE`, overrides the socket name and is passed on to agents). Only `execution.py`,
    `gui_session.py` and the doctor's version check use it
    (`tests/test_execution_imports.py`). `using(socket,
    session)` binds the socket of every command for the current context (a context
    variable; another thread is not bound; `bound()` reads it): a hook's server half in
    `lado server` binds the session's recorded one, and a session with none bound as None
    makes `socket()` raise `NoSocket`, a `TmuxError` naming `lado stop` and `lado start`. A tmux that cannot run (not on PATH, not
    executable) is `TmuxMissing`, a `TmuxError` naming the PATH it was looked up on; the
    calls that read a failing command as a gone session or window (`has_session`,
    `window_names`, `popup`) raise it instead, so it never reads as "gone". `list_windows`
    (the session loop's window check) raises on any failure, also for a gone session,
    never an empty list. A window's name is its agent's: `new_session` and `new_window` set
    `allow-rename off` globally on LADO's server, so no program renames it, also when the
    user's tmux.conf allows that (a human's `rename-window` still would).
    `without_agent_vars` (`clean_env` for this process) drops a parent Claude Code's
    variables and the calling agent's LADO identity (`LADO_SESSION`, `LADO_AGENT`,
    `LADO_INSTANCE`; every other `LADO_*` stays) from every tmux call, the popup, a UI
    terminal and an agent's environment
    (`agent_env.layers`): a session the supervisor's `lado mcp` starts never runs as that
    agent. `runs._popup` keeps its `env -u`: the tmux server builds the popup's environment.
    `server_running` is the one look at whether a server runs on a socket (`list-sessions`;
    it never starts one). `new_session` sets `exit-empty on` (tmux's default) first in its
    chain and takes `before_attempt`, run before each attempt, also the one after
    `SERVER_ENDED`, and returns what it said: `runtime.start_session` passes
    `gui_session.ensure_server`. tmux.py knows nothing of macOS (a test: it does not import
    `gui_session`).
  - `gui_session.py`: where a process runs on macOS (docs/design/agents.md): `place()`, a
    `Place` (`other` but on a Mac, `gui`, `remote`: outside the graphical session while
    someone is logged in to it, `no-gui`, `unknown`) by its audit session's flags
    (`getaudit_addr` through ctypes, `flags_from`) and `launchctl print gui/<uid>`, never by
    its environment; `LADO_MACOS_PLACE` (gui, remote, no-gui; only tests, `tests/conftest.py`
    sets `gui`) replaces it on a Mac. `server_place(socket)`: the same of LADO's tmux server,
    by a probe it runs (`run-shell`, `PROBE` with `-I`: it imports nothing of LADO), None
    when no server runs (asked first, so it never starts one). `start_server`: a launchd job
    of `gui/<uid>` (a plist under `LADO_HOME/launchd/`, removed in any outcome; label
    `LABEL_PREFIX.<socket>.<pid>`) that starts tmux with `exit-empty off`, waited for
    (`START_TIMEOUT`), then booted out; the server stays. `ensure_server`: that, only from
    `remote` with no server; a failure is `LAUNCHD_FAILED`, a warning, and the server starts
    here instead. The texts (`OUTSIDE_GUI`, `NO_GUI`, `PLAN_REMOTE`) name no provider:
    `fill` puts in the titles and hints of `Provider.keychain_login`.
  - `agent_token.py`: the token of an agent's launch (docs/design/agents.md), standard
    library and `lado.state` only (`lado.telemetry` once it logs), so `lado mcp`'s front
    stays lean: `mint` (made by `providers.agent_env` for each launch, the key
    `LADO_HOME/agent-api/keys/<id>` made by the first), `verify` (raises `Refused` with a
    fixed reason, never the token; makes no key; an id is checked before any file is
    opened), and `refusal`, the one check of `lado hook`, `lado mcp` and the login wait:
    `None` to go on, else why it stops, logged to `hooks.log` and the error journal (a
    key that is gone or cannot be read with the way out, restart the session, whose `mint`
    takes a key it can read or makes one); no token goes on, logged once per launch by the
    marker `token-missing` in the agent's config folder. `record_key` writes the launch's
    token's key id into its config folder (`token-key`, 600, by `providers.agent_env`), and
    `key_gone` takes a refusal for "unknown key" as the launch's key gone only for that id;
    `refusal`'s `mark` (a hook's) is called then, and a launch marked before keeps the
    refusal out of the journal.
  - `agent_env.py`: where an agent's environment comes from (docs/design/agents.md): `layers`
    (`Layers`: the login shell's, the outside folder's, `outside`, LADO's secrets,
    `lado_secrets`, and the session's project's variables and secrets it is given, which
    `runtime.agent_layers` reads), `merge` (each over the one before, an agent CLI's login
    variables, given as names, taken whole from the highest layer that sets any), `resolve`
    (both), `for_git` (the
    environment of LADO's own network git, gitcache's and clone's: the process's, the
    outside folder's over it, then a project's layer when given; no login shell; a call
    that names its `remote` gets the saved git servers' `GIT_CONFIG_*` over it,
    `git_servers.variables`, and the old-git refusal for a saved server's remote). `merge`
    and `for_git` drop `GITHUB_VARIABLES` (GitHub's tokens, `GH_HOST`, `GH_CONFIG_DIR`) of
    every layer: they come from the saved servers alone (`git_servers.gh_variables`;
    `for_git`'s `GH_CONFIG_DIR` is `<LADO_HOME>/gh`), and `layers` keeps them for
    doctor; `merge` drops `GITLAB_VARIABLES` too (an
    agent's glab: `git_servers.glab_variables`). And
    `command`, the window's command that runs the agent with exactly that environment.
    `acting_for` binds, in a context variable, a session's record (and an `inherit`
    session's environment its front sent) for the resolves of a tool's call in `lado
    server`, never the server's own environment; `acting` says whether one is bound
    (`runtime.git_environment`), and `setting` reads LADO's own settings of a launch
    (`LADO_ENV_DIR`, `LADO_REPOS`, `LADO_TEMP_PARENT`) from that record while one is, else
    from the process (`providers.base`). `read_folder` is
    the one reader of a folder of variables, the outside folder's and a project's secrets
    folder's (`Folder`: the values and each file not used with why); with `own`, for a folder
    only LADO writes, it also refuses links (`LINK`) and modes others may use (`LOOSE_FILE`,
    `LOOSE_FOLDER`) and reserves the names `own` says; `check_entry` is its check of a file
    that needs no content.
  - `interpreter.py`: `run_module`, the one way LADO starts a process of its own with its
    own Python (`providers.lado_command`: hooks, `lado mcp`, the popup, the
    UI server; the window command; the MCP secrets wrapper). LADO's own processes never
    import from the agent's cwd, a repository LADO does not control: `python -m` would put
    it first on `sys.path`, so a `json.py` or a `lado/` there would run inside LADO with the
    user's keys. A loader under `-c` drops it (`''`) before importing anything but `sys`,
    then runs the module as `-m` would. Not `-P` (3.11+ only) nor `-I`, which also drops
    PYTHONPATH and the user site, where a user's LADO may be installed. Never `-m` for one.
    Each such process pays for its imports: `lado.__version__` is read from the package's
    metadata only when asked for (`lado/__init__.py`'s `__getattr__`; use it as
    `lado.__version__`, never `from lado import __version__` at a module's top), and
    `cli.py` imports `doctor`, `update` and `server` only in the commands that use them
    (`tests/test_lazy_imports.py`).
  - `mcp_exec.py`: a kit's MCP server whose `env` refers to `${NAME}`: its value never goes
    on disk. `kits.ResolvedAgent.mcp_servers` checks each name is set in the agent's
    environment (else `KitError`, before the start) and gives the CLI the command
    `lado.mcp_exec --name <server> <templates> -- <command...>` (`wrap`, `run_module`, both
    with the interpreter to name, `base.LADO` for a rendered launch), with
    only the literals in `env`; the templates are JSON in base64, so no CLI expands them
    (Claude Code expands `${VAR}` in a server's args, OpenCode and Kilo `{env:VAR}` and
    `{file:...}`). The CLI passes its whole environment, the agent's, to a stdio server
    (checked by hand: providers/claude.py, opencode_family.py; Codex passes only a few
    variables and those its `env_vars` names, so codex.py names every variable of the
    agent's environment there, never a value); the wrapper fills the
    templates from it (`expand`; an unset name is one line on stderr and exit 1) and execs
    the server. Only the standard library; `VARIABLE`, `references` and `expand` are the
    one parser of `${NAME}`, also kits.py's.
  - `text.py`: the one rule of a line of visible text (openspec capability visible-text):
    a character is hidden when its Unicode category is Cc, Zl, Zp or Cf, but U+200D ZERO
    WIDTH JOINER (`hidden`, `first_hidden`). A one-line field its writer gives is refused
    naming the first one (`named`: `U+XXXX NAME`; `refusal`, the words after `... one
    line`): the session's title, `send_message`'s summary, `ask_human`'s question and
    choices, `flow_advance`'s `note_summary`, `flow_start`'s `human_language`,
    `write_artifact`'s title and summary. A line
    LADO takes from the human's longer text is cleaned (`one_line`: Cf removed, the others
    a space), the whole text kept in the body whenever the line is not exactly it: the
    human's chat message and own answer (`runtime._human_text`), a gate's comment and a
    `lado flow-set` reason as the next step's note, a loop limit's cancel reason, an
    uploaded file's title. No other copy of the check. Only the standard library.
  - `terminal.py`: an agent's terminal for the UI (design in
    [docs/design/ui.md](ui.md), section Terminal): `open` (a viewer tmux session
    with the agent's window linked in and a `tmux attach` on a pty), `open_login` (a login
    window's own session attached in control, kept at close; `login_ended`), `NoTerminal`,
    and `close_viewers`, which `lado stop` and the UI server's start use; viewers are found
    by their tmux labels (`@lado-viewer`, `@lado-home`, `@lado-session`) only. Never a
    read-only tmux client: tmux would refuse LADO's own `send-keys` while one is attached.
    Through `execution`: a `Terminal` keeps its session's backend, so its size checks and
    close reach the session's recorded socket from the server's worker thread;
    `close_viewers(session)` acts on that session's socket, `close_viewers()` on the
    process's and each one a session recorded.
  - `kits.py`: kits (agent roles, skills, MCP servers, flows): lookup (the installed kits,
    then built-in; no folder: a repository's own folders are never read for kits, so the
    kits are the same for every session and folder), `dependencies` (`lado`: the
    oldest LADO the kit runs with; `skills`: skill packs by `<git-url>@<tag|commit>` or a
    folder relative to the kit), `supervisor` (the kit's agent that leads a session; the
    agent name `supervisor` is reserved for it), `--without` (`kind:name@kit` in one kit
    before the kits combine, `kind:name` in the whole session after; the order is in
    `resolve`'s docstring; `agent:<name>` of a kit's supervisor is read as `@` its kit,
    `_supervisors_by_kit`, as older LADOs stored it), the session's lead (`Environment.lead`, kept apart from the
    worker roles: the one kit supervisor, else the built-in default kit's supervisor, with
    `Environment.warnings` for how the kit supervisors that do not lead are used; `lead_line`
    says who leads), the lead skills of the built-in lead (`Environment.lead_skills`, built
    only from `Environment.kit_supervisors`: each kit supervisor that does not lead, but
    the default kit's, with the `--without` items applied; its `skills:` is checked as if
    it led, so a skill its kit does not have is an error; a skill `lead-<kit>` the lead
    would get besides is refused with both ways out),
    a name in two kits refused with both ways out (`KitError.switch_off`), `expects.skills`
    (skills another kit of the session must bring; `resolve(expected=REQUIRE)`, the
    default of every session path, refuses a session where none does or `--without`
    switches one off, and `ASSUME`, only for `lado kits check` and `lado kits show`, takes
    them as visible to the kit's agents), `expects.commands` (CLIs the kit's agents need,
    names of `COMMAND`; `Kit.expects` is an `Expects` of both lists; `missing_commands`
    looks for them on a PATH it is given, `commands_error` is the one text of a launch
    refused for them; `EXPECTS_SINCE`, per key, the LADO `warnings` asks a kit to need), a
    flow state of
    a kit's supervisor read as the lead's (`kits.LEAD`), validation, and the installed kits:
    rows of the `kits` table in lado.db (`state.InstalledKit`; `installed_kits` gives each
    as a `Found` with its row in `Found.installed`), which `lado kits add/update/remove`
    write: a kit from git by address, tag and the tag's commit at install time, read from
    `gitcache.clone_dir(address, tag)` (not kept), or a folder read in place; `marketplace`
    is the `-m` it was added from, else NULL, never guessed. An installed kit's folder name
    need not be its name (`load` with `named_folder=False`), but its kit.yaml must give the
    row's name, else `KitError` with `remove` and `add`; a missing folder is a `KitError`
    with the same way out, no network. Its origin (`Found.link`, `Kit.origin`,
    `Kit.source`) is the row's. A kit is one repository with kit.yaml at its root;
    `version` is required of every kit and must agree with the tag `vX.Y.Z` it is installed
    by (a commit, a branch or `kits/<name>/` is refused). `plan_add` / `plan_update` say what
    an add or update would do (an `Install`: tag, commit, source, marketplace, MCP servers,
    whether to ask, warnings such as a moved tag; the clone made, nothing installed) and
    print nothing; `install` writes the row (an update keeps `marketplace` and
    `installed_at`, sets `updated_at`); `outdated` compares each installed kit with its
    remote's tags. `LADO_HOME/kits`, where older LADOs kept links, is never read: while it
    is there, `legacy_hint` (printed by `lado kits` and in "kit not found") gives the
    `lado kits add` of each entry in it (`@<tag>` for a version tag; none for a multi-kit
    `kits/<name>/` link) and `then delete`; LADO never changes it. `load` never uses the network (a git pack not in the cache
    yet is `Pack.skills is None`); `fetch` clones it; `resolve` builds an `Environment` only
    from fetched kits. An agent sees the session kits' own skills, its own kit's packs and
    the packs of kits without agents (`Environment.shared`, `.private`). A provider gets an
    `AgentSpec` (prompt, skill folders, MCP servers, and `read`: folders the agent reads
    without asking that are no skills: Claude Code `--add-dir`, Kilo and OpenCode
    `external_directory`, beside the agent's `temp_dir`), never the kit itself. `builtin_kits/`:
    kits shipped with LADO (`default`: supervisor + worker). LADO's own instructions to
    agents stay in `runtime.py` and are appended to the role. `LADO_HOME/sources.yaml` of
    older LADOs is not read; while it exists, `migration_hint` says how to move.
  - `gitcache.py`: the git cache: one clone per (address, tag or commit) in
    `LADO_HOME/cache/<repo>-<hash>/<quote(ref)>`, made in a temporary folder and renamed;
    a clone that is there is never fetched again; a branch is refused. Packs and
    `lado kits add/update` use `fetch_pinned`. Nothing cleans it yet. `remote_tags` (`git
    ls-remote`, an annotated tag's commit) is the one look at a remote's tags per add,
    update or outdated; `latest` sorts `VERSION_TAG`s by semver precedence (a pre-release
    only with `pre`). `clone_branch` and `refresh` keep a marketplace's clone on its main
    branch. All of LADO's git commands for kits and marketplaces are here, with `NO_PROMPT`
    (also clone's and the projects' unpushed scan's); the network ones (`_git(..., remote=)`) run in
    `agent_env.for_git()`, never a project's layer, and their failures are told by
    `clone.explain` after gitcache's own heads.
  - `marketplaces.py`: kit marketplaces, git repositories with `marketplace.yaml` at the
    root (`kits:` kit name -> git address), kept in the `marketplaces` table (`list_`,
    `add`, `remove`, `set_enabled`, `update`); the official one is a row made with the
    table, no url (`OFFICIAL_URL`), never removed, only disabled. Its clone in
    `LADO_HOME/marketplaces/<name>/` is a cache: made on first use, made again when its
    origin is another address. `resolve` finds a kit's address for `lado kits add -m`
    (`kits` clones when there is no clone; only for the CLI). Never the network: `listed`
    (the list of the clone there is, None without one), `index` (the clone's `index.json`,
    format version 1 in the module's docstring and docs/marketplaces.md: entries of the listed kits,
    only `address` required, unknown keys passed over, a higher `index` "needs a newer
    LADO"; what does not agree is the `Index.problem`), `available` (each kit of the
    enabled marketplaces with a clone, `Offer`). `update_each` updates one by one, a failure
    is that marketplace's text and the others go on (the CLI and the API); `kits_from` the
    installed kits added from one (`lado marketplaces remove` names them).
    `MarketplaceError`; it does not import `kits`.
  - `flows.py`: the flow format (`flows/<name>.yaml` in a kit: work, gate and end states;
    a work state's optional `produces` lists the artifacts its step must write, a work or
    gate state's optional `reads` the run's artifacts its step or the human at the gate is
    shown, by their latest records; both checked against `ARTIFACT_NAME`, the one pattern
    of an artifact's name, which `artifacts.NAME` is; a name in `reads` must be one some
    state produces and not one of its own `produces`; the docstring has the rule of
    artifact or note) and its validator (`parse`; `needs`, the states of LADO 0.26 and
    older, is refused with `NEEDS_REPLACED`, also in a run's snapshot), and `lint`, the
    graph rules a flow loads with but should not break: a state no end can be reached
    from, a cycle with no `max_visits` state and no gate on it, a name in `reads` that no
    state before the reading one produces; only `lado kits check` fails on them
    (`kits.lint`), never loading a kit, `lado kits add` or a run's snapshot. `runs.py`: flow runs: start (own worktree and branch, shared by the
    run's workers), step messages from `lado`, `flow_advance` (refused while a `produces`
    artifact has no latest record of the state's current visit, `artifacts.produced`, by the
    name the caller writes it with; fail closed on the store's errors; the counted records
    attached to the step's note first; docs/design/artifacts.md, Flows), loop limits, gates (the run
    waits for the human), end (finish workers, remove the worktree if merged), cancel and
    `lado flow-set`. A run keeps a snapshot of its flow. A step whose `agent` is
    `kits.LEAD` (`supervisor`) is the session's lead's (`runs._lead_step`, by the name in
    the snapshot, never by the supervisor's role): the step of a kit's supervisor, and so
    also `agent: supervisor` in a kit with no supervisor of its own. A waiting run has one open gate
    record (`state.Gate`); `runs.answer` is the only way to answer it, called from
    `lado answer` and the UI server's API, never from an MCP tool; the answering surface
    (popup, CLI, UI) stays outside that core. A gate that opens asks the lead for its
    recommendation (`runs._ask_recommendation`, `runs.recommendation_request`; How agents
    talk), and `runs.resume` asks again for each open gate without a given one, and tells
    the new supervisor of the questions a stop closed. A run name is started, and a run
    cancelled, by one call at a time in the process (`_busy`, keyed by the run's folder,
    under `_busy_lock`; `_claim` for a given name or a cancel, `_claim_next` for the next
    free name and folder); a start clears the empty leftover of a cut start of its run
    (`runtime._clear_leftover`, only when the run's branch is there, `GitWorkspace.has_branch`,
    never a branch a run or an agent of the session has), and a cancel of a cancelled run
    closes the workers a cut cancel left. `_commit` binds `runtime.git_environment` for a move that
    ends the run, before the move is stored (agent-api.md, "The run tools in the server").
  - `mcp_stdio.py`: the process of an agent's LADO MCP server (`lado mcp`, and what each
    provider's config starts, `providers.base.mcp_server`), importing the standard library
    and `agent_client` only: no LADO state, no MCP SDK (`tests/test_lazy_imports.py`). With
    no server's address in its environment (an older LADO's launch, left running by an
    upgrade outside `lado update`) `main` serves the notice front (`notice`: one line in
    `hooks.log` by `agent_client.older_launch`, then `initialize` with
    `agent_client.OLDER_LAUNCH` as its instructions, the lists empty, `EMPTY_LISTS`, each
    `tools/call` an error result carrying it, `ping` `{}`, any other request `NOT_FOUND`
    carrying it, until the end of its input). Otherwise it checks the agent token through
    the server (`agent_client.mcp_refusal`) and exits on a refusal before it claims fds 0
    and 1; then it claims them as the SDK's `stdio_server` does (`claim_stdio`), and its
    `Front` relays: each request but a tool call goes in order to the server
    (`agent_client.mcp_answer`) with the client's kept `initialize` params, and its messages
    to the client, or a JSON-RPC error (`INTERNAL_ERROR`) saying why the server did not
    answer (a `Failed` also journaled `mcp:stdio`, once); `mcp_ready` after the first
    `tools/list`; each tool call (`_tool_call`: a name given) goes to the server
    (`agent_client.mcp_call`) on a thread of its own (`_call_server`), its answer or error
    (`CallFailed`'s text) written when it comes, and one without a name gets the front's
    `INVALID_PARAMS`; a notification, a client's answer and a line that is no request go
    nowhere. One thread only reads the client's input and hands its lines to another that
    handles them; at the input's end it ends the process with code 0 (`die`) in any state,
    a tool call in progress cut, after, within `WRITE_GRACE` (1 s), a line to the client. A
    failure of its threads is journaled (`mcp:stdio`) and ends the process. `instructions`
    is `mcp_server`'s too.
  - `mcp_server.py`: MCP tools for agents (`send_message`, `ask_human`, `read_messages`,
    `list_agents`, `flow_advance`, `flow_status`, `write_artifact`, `read_artifact`,
    `list_artifacts`; `send_message`, `ask_human` and `flow_advance` take `artifacts` to
    attach; `read_artifact` returns an image as MCP image content, the SDK's `Image`, after
    its facts, when `artifacts.read` gives it as `Shown`; the supervisor also gets
    `spawn_worker`, `finish_worker`, `flow_start`, `flow_cancel` and `start_session`,
    `COMMAND_TOOLS`, unless it is read-only: then they are not listed, and a call of one
    is refused as `role <r> is read-only: <tool> is not available`; `list_models`, read-only
    or not, `model_settings.cli_models` through `runtime.list_models`; and `recommend`, the
    lead's own, read-only or not: `runtime.recommend`). No tool answers a gate or a
    question. Every tool's result, or its error, carries the caller's queue, delivered by
    the channel `tool_result` (`_Server.call_tool`, `runtime.take_mid_turn`; How agents
    talk): a text block and `lado_messages` in the structured content, made by `carry` on
    the JSON form (`carried`, `with_lines`; `carries`: a JSON-RPC error or an
    input request carries none). `build(..., carry=False)`, the server's, takes no queue:
    `agent_api.mcp_call` takes it with the answer. `read_messages` is async, so it runs on
    the thread of the SDK's loop, the one holding the server's transaction. `answer` gives the messages the SDK sends for one
    request but a tool call (the protocol's housekeeping, or any other) in a session of its
    own (a handshake client's
    after its `initialize`, `OPENING`, whose answer is dropped; a 2026-07-28 request
    alone), up to its result or error, or a listen's acknowledgment, within
    `ANSWER_WITHIN`; a message the SDK cannot read is `agent_api.Unreadable`. `call` gives
    the answer of one `tools/call` so, with no limit of time.
  - `artifacts.py`: artifacts, named documents of a session (contract:
    [docs/design/artifacts.md](artifacts.md)); the only module the rest of LADO
    calls for them (MCP tools, CLI, runs, runtime, doctor, the UI server): names (`NAME`,
    full names parsed by the last `/`; `/<name>` the session's, for a run's worker too),
    scopes and the rights to write (`_writable`), where an agent's file may come from
    (`_own_file` and `folders`, by the one rule of `agent_client.own_file`: its `cwd` or
    recorded temporary folder, never `LADO_HOME`; in the server a file the agent's side read,
    `GivenFile` through `given_file`, its resolved path checked without opening it), the name an agent reads an artifact by
    (`as_read`, the one function for what agents are shown), limits (`MAX_SIZE`,
    `MAX_HUMAN_FILES`, and the images an agent is shown: `AGENT_IMAGES`, `IMAGE_LIMIT`,
    `IMAGE_MAX_SIDE`, each provider's number in the comment beside them), media types by
    one extension table (`EXTENSIONS`, `is_text`; `PREFERRED_EXTENSION`, one per type,
    for a download's `file_name`), the human's files (`upload`, the only writer for
    `human`: always the session's scope, named by `upload_name`, the same file again
    writes nothing), reading (`read`, an image within the limits as `Shown`, its size
    from `images.py`, the header read by the standard library; `listed`, `find`,
    `of_session`, and by id only of the session's: `of_artifact`, `of_record`),
    attachments (`resolve_attachments`, with no agent for the human; `attached`, the one builder of an
    `Attachment`, its artifact and record, with `changed` only when asked,
    `with_changed`; `read_attachments` for read_messages; `attached_line`) and the
    `Store` protocol (with `artifact(id)`), whose backend `store()` chooses. `artifacts_local.py`: `LocalStore`,
    the one backend: rows through `state.py`'s artifact functions, content in files by hash
    under `LADO_HOME/artifacts/<hh>/<sha256>` (a temporary file, fsync, rename; a file no
    record refers to is removed by `remove_session` only after `ORPHAN_AGE`, an hour).
    Nothing else touches the artifact tables or that folder.
  - `hooks.py`: neutral hook logic: agent status, handing over queued messages and, at a
    turn's end, the forgotten-reply check (`state.check_replies`, which decides each human
    message once and returns those to remind; one `REPLY_REMINDER` from `lado` each, queued
    before the queue is handed over), then the unread-text check (`state.check_unread`;
    one `unread_reminder` from `lado` for all the texts left unread); first of all the model an event names
    (`state.report_model`, with the provider's `same_model`; docs/design/agents.md). `handle`
    and what it calls are the logic of the hook's server half (`agent_api.py`), run in the
    event's transaction; `prepare` runs its waits before it (the session start's wait for
    LADO's MCP server, bounded by `HookCall.wait_until` in the server, and a read-only
    agent's fingerprint when the client sent none); `handle` records a turn's start
    (`state.set_turn_at`) and ignores a turn's end from before it (`_late`, one line in
    `hooks.log`).
  - `hook_entry.py`: the hook's light entry, the process every hook argv runs
    (`providers.base.hook_argv`: `<event> --session --agent --instance --class [--limit]
    [--read-only CWD REPO] [--stop]`), `agent_client` and the standard library only, never
    `lado.cli`; `lado.cli hook`, the argv of agents launched before, calls its `main` too.
    `main` is the hook's client half: it makes the run's event id, reads stdin, takes the
    snapshot its arguments ask for (`agent_client.take_snapshot`), calls the server half,
    prints and confirms the print, and exits 0 whatever happens.
  - `server_start.py`: the one starter of `lado server` in the background (`start`), for
    `lado ui`, `lado start`, `lado attach` and the clients ([agent-api.md](agent-api.md),
    "The start on demand"): the LADO_HOME of its environment or the one a command names,
    never one that is gone; nothing while the server's lock is held (`held`; a forced start
    waits up to `LOCK_WAIT`, 2 s, every `LOCK_POLL`, 10 ms, as long as the server it starts
    waits for its own lock, so a moment's check of the lock is no server starting) or within
    `THROTTLE` of `LADO_HOME/server-start` unless forced, a stamp the server removes once it
    serves (`up`), written by `stamp` (also `server/run.restart`'s); whether LADO keeps the
    server down (`kept_down`: its lock and the update's, `UPDATE_LOCK`, both held, opened
    read-only and never made), and whether one is starting or runs (`starting`: its lock
    held without the update's); the started server's environment (`server_env`, without
    `STARTED_BY`); who a start is for (`started_by`: `update` when `lado update` runs the
    command, `LADO_STARTED_BY`); `command`, which the
    integration tests' fake provider replaces. The server is no process's child: `start`
    runs the module itself as a launcher (`__main__`, `launch`) that starts the server in a
    session of its own, writes its pid and exits, and returns `Started(pid, log_from)`
    (`_launched`: OSError when no pid comes within `LAUNCH_WAIT`). The standard library,
    `lado.interpreter` and `lado.launch_env` only.
  - `launch_env.py`: what an agent's launch set in its environment (`LAUNCH_VARS`,
    `without_launch`), its CLI's variables (`without_agent_vars`, tmux's, also the update's
    label `STARTED_BY`), and LADO's settings a started server keeps (`SERVER_SETTINGS`); `agent_env` and `tmux` re-export
    them. The standard library only.
  - `error_lines.py`: a log's bounded append (`bounded_append`, `rotate`, `trim`) and an
    error's scrubbed form (`scrub`, `fingerprint`), of the standard library only, for the
    hook's client; `telemetry` re-exports them.
  - `agent_client.py`: the client half of a hook and of `lado mcp` (docs/design/agents.md; its
    light entry beside `lado server`: [agent-api.md](agent-api.md); an address
    `tcp://<host>:<port>` is a TCP port, any other a socket's path), the standard
    library, `lado.fingerprint`, `lado.lado_home` and `lado.error_lines` only, no LADO
    state: the call (`HookCall`, with its event id, class and limit), the answer
    (`Answer`), the token's variable (`TOKEN_VARIABLE`, which `agent_token.VARIABLE`
    names), the fingerprint's time (`STARTUP_RESERVE`, `QUEUE_RESERVE`, `deadline`,
    `budget`), `snapshot` and `take_snapshot`, the two calls of the server half for a hook,
    `hook_event` and `hook_done`, the five for `lado mcp`'s front (`McpCall`,
    `Refused`): `mcp_refusal`, `mcp_answer` (the SDK's messages for a request
    of `HOUSEKEEPING`), `mcp_call` (a call of `SERVER_TOOLS`, one request
    of its own `Lado-Call-Id`, `TOOL_ANSWER_WITHIN`; `CallFailed` with `NOT_MADE` or `cut`'s
    text by `WHERE_SEEN`; `Delivered`, an attempt written whole; for a tool of
    `ENVIRONMENT_TOOLS` this process's environment as `environ`; `server_failed` the
    agent's error of the server's failure, with where to check for a tool of `WHERE_SEEN`
    after a 5xx; a long call of `LONG_TOOLS` answered 202 polled by `_polled` on `POST
    /mcp/operation`, `OPERATION_POLL` a poll, to the tool's deadline, with `cut`'s
    `STILL_RUNNING`, `RESTARTED`, `UNKNOWN_OPERATION` or `WENT_AWAY`)
    and `mcp_ready`, and
    `report_error` for the client's own errors. The rule of write_artifact's file lives here
    for both sides (`own_file`, `checked`, `read_file`, `MAX_FILE`, `FileRefused`;
    `call_file` reads it on the agent's side with the folders `GET /mcp/tools` gave). Each
    is a request to `lado server` over the socket at `LADO_AGENT_API_ADDRESS` (`_request`;
    without the address, an older LADO's launch, `OlderLaunch`, whose `OLDER_LAUNCH` a hook
    writes once per event to `hooks.log` by `older_launch`, queueing nothing, and an error
    report sends nothing; every request naming its agent by the headers of
    `IDENTITY`, the budgets `_Budget` and `_attempts`; outcomes
    `Unreachable` (`NotListening`: no socket or nothing accepting, which asks
    `server_start` for the server, started at most once per process, `_ask_for_server`, or
    while LADO keeps it down is `KeptDown`, no attempt after it for a hook, queued as
    `starting`, but tried again by the front of `lado mcp` (`waits_kept_down`), or while a server is
    starting, `_starting` (`_started`'s pid runs, `_runs`, or `server_start.starting`), is
    `Starting`, tried again within any budget: `_not_listening`), `Late` (a busy server's
    503, a connect timed out), `NoTimeLeft`, `NoServer`, `Failed`, `NoAnswer`, one line each
    in `hooks.log`: [agent-api.md](agent-api.md), "The client as built"). What the server did
    not take, an event, a print's confirmation or an error report, goes to the launch's
    queue with why (`_queue`, `_cause`, `agent_queue`). The answer carries the ids of the messages it hands over
    (`Answer.messages`).
  - `agent_queue.py`: the on-disk queue of a launch, for both halves, the
    standard library only ([agent-api.md](agent-api.md), "The on-disk queue"): its variable
    (`VARIABLE`), the entry's format and kinds (`EVENT`, `PRINTED`, `ERROR`), its optional
    cause (`CAUSES`: `LATE`, `STARTING`, `UNREACHABLE`; `cause` reads one), the caps
    (`ENTRY_MAX`, `ENTRIES_MAX`, `QUEUE_MAX`), the client's `write` (whole, renamed; over a
    cap a line in `DROPPED`), the server's strict `read` (a `Batch` of entries in order and
    the refused with why), `refuse` (into `REFUSED`, the newest `REFUSED_KEEP` kept),
    `waiting`, `dropped`, `dropped_times` and `clear_dropped`.
  - `agent_api.py`: the server half of a hook and of `lado mcp` (its move into `lado server`:
    [agent-api.md](agent-api.md)); it imports `hooks` and
    `providers` in the hook's calls only, as `lado mcp` loads it before its first answer,
    and never `mcp_stdio`. `tool_set` names an agent row's tools (`SUPERVISOR`'s or a
    worker's, read-only or not, `none` without a row). `mcp_answer` answers a request of the
    protocol's housekeeping with `mcp_server.answer` on the agent's SDK server, built once per
    launch and tool set and kept in `_built` (`_server`; its lock only for the mapping; each
    entry's own lock for its build alone; agents gone dropped at the next build and by the
    server's chores, `drop_gone`). `mcp_call` makes a call of the simple tools on that
    server once per call id (agent-api.md, "Tool calls in the server": the `started` row
    of a call that changes state, and its failure kept as its answer, `_keep_failure`;
    `read_messages` in one transaction, the queue taken with the answer before the client's
    wait ends, `NotMade`); `operation` reads a long call's row for its poll (answered
    within `agent_client.KEEP_OPERATION`, `RUNNING`, `UNKNOWN`; `state.request_row`);
    `mcp_folders` gives the folders of an agent's file.
    `mcp_refusal` is `agent_token.refusal("mcp", …)`; `mcp_tool_set` (a refusal raises
    `agent_client.Refused`; a `SchemaError` is no row) and `mcp_ready` (nothing without an
    instance or for a refused token) check a token they are given before any read, and
    leave a missing one to `mcp_refusal`'s single "no agent token" line. `hook_event` checks `lado.db`, then the
    agent token (`agent_token.refusal`) before any read of state, drops an earlier launch,
    parses the event, runs `hooks.prepare`, then `hooks.handle` in one `state.transaction()`,
    logging an error to `hooks.log` and the error journal (`hook:<event>`) inside it, so
    what the event did before the error commits and what it handed over waits to be typed
    in. `parse_event` gets the launch's data (`_launch`, a `providers/base.HookLaunch`): the
    agent's environment in its process; with `in_server` (the server) the model server of
    `Provider.launched_on` and `model_settings.kept_keys`, read once and only for an error.
    With `in_server` every tmux command of the event, its typing after the commit included,
    goes to the session's recorded socket (`_socket`, `tmux.using`; `tmux.NoSocket` is one
    `hooks.log` line, never journaled), and the event's id and its answer (`answer_body`)
    are the transaction's last write (`state.store_request`); a refused hook does nothing
    and exits 0. In the server a failure outside `hooks.handle` (the transaction's begin or
    commit, a read, `hooks.prepare`) raises `NotProcessed`, journaled (`server:agent-api`),
    keeping nothing. `queued`: an event from the launch's queue, applied without an answer
    (`hooks.prepare` waits for nothing, `hooks.handle(answered=False)` has a turn end's queue
    typed in). `hook_done` marks a printed answer's messages printed by their ids
    (`_mark_printed`, `Answer.messages`; without ids, since the hook's start) when the CLI
    takes it so, or logs a failure of the client the same way and makes those typed.
    `mark_refused` marks a launch whose hooks LADO refuses (its key gone, its version not
    served) once (`state.mark_refused`), tells the senders of its failed messages after the
    commit, through the session's socket in the server, and never raises (`agent-api:mark`);
    the server half's token check and the server's entry call it
    (docs/design/agent-api.md, "A refused launch").
  - `model_check.py`: the one check of a model chosen for a session (`lado start
    --model`, the launch window): `check(provider, model, env)` reads the CLI's
    `Provider.model_list` (its aliases, and its own list from its list command, run with
    the agents' environment within `base.MODEL_LIST_TIMEOUT`, or its local cache; never a
    model API) and gives a `Verdict`: `default` (no model), `ok`, `warn` (no list, with
    why) or `refused`, with the words the CLI, the API and the UI show. `verdict` gives it
    for a list read before (kept by `model_lists.py`), or for another's list named by `whose`
    (a model server's, `model_settings.py`).
  - `model_lists.py`: the agent CLIs' lists of models kept by the process between calls
    (LAD-399). `read(provider, env, fresh=False)` gives a CLI's list and whether it was kept:
    kept under the CLI's name and a SHA-256 of `env` (in memory only), given again while a
    stat fingerprint (inode, size, mtime, ctime) of the CLI's program on `env`'s PATH,
    resolved, and of each path of `Provider.model_list_sources(env)` is unchanged and `KEPT`
    (600) seconds have not passed; `fresh` reads now. A list with `models` None and not
    `fixed` is never kept and drops the kept one. One key is read once at a time (a lock per
    key; a waiter takes the read begun after it asked); a read holds no other key. `Lists(env)`
    is one call's view, a `model_settings.Listing`: each CLI's list at most once, `anew`
    (read now unless this call did), `read_all` (the lists it lacks, at once in threads, the
    environments resolved in the caller's thread). `forget()` for tests (an autouse fixture
    of `tests/conftest.py`). Callers: `runtime` (`list_models`, a start's, a resume's
    and `spawn_worker`'s checks) and `server/launch.model_list`; `lado doctor` reads the CLI
    itself, every time.
  - `model_servers.py`: what a model server is, from its address (`lado model-server
    probe`): `address` (the root, `http://` added visibly; ValueError for one it does not
    probe), `probe` (the model list, then Ollama's and LM Studio's own endpoints, the model
    list with `anthropic-version`, one empty POST per API and a control POST in threads,
    each within `TIMEOUT`, its name lookup included, a POST with no answer once more within
    `LATE_TIMEOUT`; only the POSTs and that second list
    carry `anthropic-version`, the plain list decides the type and the models; no redirect
    followed) giving a frozen `Probe` (address, type, proven APIs, models or no list with
    why, the models LM Studio types as `embeddings`, the `late` APIs that did not answer
    either time, neither proven nor missing, with `late_warning`) or a `ProbeError` with its hint (the
    container's `host.docker.internal`), and `lines`, the command's output (`(embeddings)`
    after such a model). `probe`'s `command` is the
    command run without its address, named by the asks-for-a-key line and the container's
    hint (`lado model-server probe`, or `add`). `clis` (and `Probe.clis`) names the
    CLIs whose provider's `server_api` (`providers/base.py`, one of `SERVER_APIS`) the
    server proved and whose `refuses_server` takes its type, `Probe.refused` each that has
    the API and refuses the type, with why; `is_local` whether a host is the human's (`localhost`,
    `host.docker.internal`, a loopback, private or link-local IP; no name resolved);
    `in_network` that, or a name of a local network, for a start's warning of an unknown context;
    `plain_http_warning` the warning for a key over plain `http://` to a host
    that is not; `context_limits` what a server reports of its models'
    context (three GETs at once within `LIMIT_TIMEOUT`, read by shape: LM Studio's loaded context,
    Ollama's running model, a list's `max_input_tokens`, `context_length` or `max_model_len`, with
    `max_output_tokens` or `top_provider.max_completion_tokens`; never raises); standard library only,
    the key only in the requests' headers. `ask`, `ask_all`, `no_answer`, `NoRedirect` and
    `Answer` (its `headers` by lowercase name, read by a git kind's `rights`) are its request
    path, shared with the git server probe.
  - `git_kinds/`: the kinds of git server, one module each (`github.py`, `gitlab.py`, the
    frozen `base.Kind`: the user API's request with the token in the kind's header, the
    login told from its answer as one line of visible text, the refusal of a token, the user
    name git sends, the host tool, the variable of its config folder (`config_variable`), its
    word for a change request (`changes`), the oldest version LADO signs in (`tool_oldest`)
    and the rights it needs besides (`tool_needs`, `tool_missing`: GitLab's `api`), the token
    page and its scopes; `needs`, the rights agents
    need of a token, the one to clone first, and `rights`, the rights the server tells of it:
    GitHub's `X-OAuth-Scopes`, GitLab's `personal_access_tokens/self`, whose `api` grants both
    repository rights (`granted`); None when it tells none); `KINDS` in `__init__.py` is the one
    list of them (`--kind`'s choices, the probe's requests).
  - `commit_authors.py`: who agents and LADO's first commits sign as (openspec capability
    commit-authors): LADO's author and a project's in lado.db (`lado`/`set_lado`/`clear_lado`,
    `project`/`set_project`/`clear_project`, read only from a lado.db at this schema, so a
    read makes none), `check` (every author's check, a server's too), `check_git` (2.31),
    `entries` (the `user.*` entries `git_servers.variables` lays), `git_own` (git's own
    author where a path is, the launch's entries left out, on the agents' environment a
    call in `lado server` bound, `_git_env`, else the process's), `in_effect` (project → the last
    server by host with an author among the repository's remotes, a clone's URL given as one
    more → LADO's → git's own → none, with its source; what git takes under the laid
    entries), `unsigned` (the places
    where nobody signs, for the CLI's lines after a clear and on a show) and `author_variables`
    (the `GIT_AUTHOR_*`/`GIT_COMMITTER_*` names an environment holds); the CLI's lines.
  - `git_servers.py`: the human's git servers (`lado git-server add|list|check|remove`):
    `check` (a saved server asked again with its saved token, judged by its saved kind: a
    `Check` with its outcome, the rights it lacks and its lines in the command's and the page's
    words, the one check of the command and the API; a passing one saves its login), the
    token's rights read at `add` too (`Checked.missing_scopes`, `lacks`), `locked` (one flock
    of `<LADO_HOME>/git-servers.lock` around a save, a removal and a check's login write, 10 s,
    never while a server is asked; `save` saves under it), `address`
    (`https://` added, a path kept, the default port and a trailing dot dropped; its `key`, host and port, is
    the server's identity; `BadAddress` with its line for the page; github.com, `www.` and
    `api.` alike, is `https://github.com` alone), `kinds` (GitHub alone for github.com,
    whose API is `https://api.github.com/user`, `git_kinds/github.py`), `check_kind` (no
    `--kind` for github.com),
    `check_host` (one server per host name: git's ssh forms carry no port; checked again by
    `state.save_git_server` inside its write, `HostTaken`), `check_token`, `probe` (every kind
    asked at once through `model_servers.ask_all`, no redirect, the verdicts and their words;
    `--kind` gives `Checked.unchecked`), `hint` (the same requests with no credential: the
    kind an address looks like, or why it must be chosen; a redirect refused), `add` (the one
    add sequence of the command and the page: the checks, the plain-http warning, the token
    read only then, its check, `probe`, `save`), `save` and `remove`/`remove_host` (the row in
    lado.db's `git_servers` and the token file `<LADO_HOME>/git-servers/<id>/token` by
    `project_secrets.write_at`/`remove_at`: a new server's file first, a replaced one's row
    first, its id kept; `git-servers/` itself goes once empty, and a write whose folder went
    under it tries once more; a removal whose folder stays is `Removed.warning`). `Refused`
    carries the form `field` it concerns, `page`/`page_hint`, its words without a command,
    `choose_kind` for a server that gave no HTTP answer, and `offer`/`before` for a certificate
    not trusted. A server's certificate (`ca.pem` beside its token, written and removed by the
    same writer, kept by a token's replacement, gone with the server; no lado.db column):
    `certificate`, `set_certificate`, `clear_certificate` (it returns the PEM for Undo); with
    one, LADO's requests to the server trust it alone (`_opener`, lado.git_certificates'
    context) and a check whose request fails on the certificate becomes `cert_untrusted` with
    the offer, `cert_changed` (the saved one's fingerprint differs) with `before`, `cert_name`
    or `cert_expired` (`_trust`); `gh_without_certificate` the line of a GitHub server with one,
    for the launch and doctor. `variables` (per server an empty `credential.<origin>.helper`, then
    `helper_command`, then three `url.<root>/.insteadOf` of its ssh forms and, with a
    certificate file, `http.<address>/.sslCAInfo`, numbered after
    the environment's own `GIT_CONFIG_COUNT`; nothing for no server; with `authors`, an
    agent's, `author_entries` after each server's own), `gh_variables` (an agent's `gh`:
    `GH_CONFIG_DIR` its own folder, made, with no `hosts.yml`; `GH_TOKEN` the github.com
    server's token; `GH_ENTERPRISE_TOKEN` the GitHub Enterprise server's of the repository's
    origin, else of the only one, and `GH_HOST` the origin's; the tokens ride in the launch
    file alone), `glab_variables` (an agent's `glab`: `GLAB_CONFIG_DIR` its own folder, 700,
    where `glab_config` is written whole, 600: per saved GitLab its `host[:port]`,
    `api_protocol`, `subfolder`, `ca_cert` and a `PRIVATE-TOKEN` header from `glab_command`,
    LADO's helper in its `token` mode; no token), `tool_state` (the kind's tool on a PATH and
    its version, asked with a config folder of the call's own), `tool_line` (the agent's line
    about its repository's server) and `tool_warning` (the launch's for a tool missing or too
    old); a check of a GitLab whose token lacks `api` stays ok and says what glab cannot
    (`Check.tool_missing`, `tool_cannot`), `server_for` (the
    saved server a remote reaches) and `check_git` (a `Refused` naming the version for a git
    below `runtime.GIT_MIN` on a given PATH). A server's commit author (`lado git-server
    author`): `check_author` (the name's and the email's rules, fields `name`/`email`),
    `set_author`/`clear_author` (the command and the page alike; `saved_server`,
    `saved_address` find the server), `check_author_git` (below `runtime.GIT_AUTHOR_MIN`, 2.36,
    the version `includeIf hasconfig:` needs), `author_text`, `author_files` (an agent's author
    files, only `[user]` name and email) and `author_entries` (the `includeIf` entries of a
    server's address forms, escaped for git's wildmatch). The HTTP client is imported by `probe`
    alone: hooks and launches import this module.
  - `git_certificates.py`: a git server's certificates, with `cryptography`: `chain` (the DER
    certificates of a bare TLS handshake that checks and sends nothing; the private
    `_sslobj.get_unverified_chain` before Python 3.13, pinned by a test), `offer` (the authority
    to trust: the chain's top when it signed itself, else its issuer by `CA Issuers` links, at
    most `LINKS`, `LINK_TIMEOUT` and `LINK_MAX` each, no header but `User-Agent`, no redirect,
    a certificate kept only when it signed the one below; else the highest held, `intermediate`,
    or the server's own, `own`; offered only once a connection trusting it alone reaches the
    server, else `NoOffer` with `NAME`, `EXPIRED` or `TLS`), `context` (that PEM alone, an
    intermediate taken as the last authority, the Common Name never a host name), `from_file`
    (a file's checks: 1 MB, a PEM certificate, not all expired; the certificates alone kept),
    `parse` and `describe`. Loaded by a check, an add and the listing, never by a launch.
  - `git_credential.py`: LADO's git credential helper, run by git with LADO's Python
    (`interpreter.run_module`) and its arguments (`--home`, `--server`, `--user`,
    `--address`): `get` prints the user and the token read by the link-refusing reader of
    LADO's secrets, or `quit=1` and one stderr line with no token file; `store` and `erase`
    do nothing; `token`, glab's header command, reads no stdin and prints the token alone, or
    nothing, the stderr line and exit 1; it never opens lado.db.
  - `model_settings.py`: the human's model servers, configured models under names and agent
    CLIs' default models (`lado model-server add|list|remove`, `lado model
    add|list|remove|default`, and Settings → Model servers and Agent CLIs through
    `server/model_entries.py`):
    `check_name` (one line of visible text, 1 to
    64 characters, no spaces at its ends), `add_server` (probe, then the key file, then the
    row; `--replace` probes with the new or the kept key and updates the row; a failed
    insert removes the key it wrote; `note` gets a line for each other saved server at the
    same address by `same_address`), `remove_server` (refused while `state.models_on` names
    models, the hint one `lado model remove` for all and a second hint naming
    `--with-models`; the foreign key backs it; `with_models` removes the server's models, the
    defaults on them and the server in one transaction,
    `state.remove_model_server_with_models`, reporting each model to `removed` and each CLI to
    `cleared`; with `confirmed`, refused, nothing removed, when the server's models
    are not those names), `check_model` (the checks of `add_model` in order, saving nothing:
    name (unless None), CLI, model, a server given, server saved, the provider's `server_api`,
    a name its CLI reads as its own (`Provider.reserved_model`), a probe with the kept key (`probe_saved`, or the `probe` given: the page's kept one), the
    API among those proved, not an embeddings model, the model against the server's list by
    `model_check.verdict(whose=…)`; without a name, its `default_name` checked by `check_name`,
    a refusal under the model's field; a `Checked`), `add_model` (`check_model`, its server
    probed now, then the row; `name` None takes `default_name`: the model, whole; a taken one
    ` · <CLI>` (held by another CLI's model) or ` · <server>` (by the same CLI's), then
    ` · <server> · <CLI>`, then ` (2)`…, cut to 64 before its suffix), `rename_model`
    (`state.rename_model`: the row's name and `folded`, its id, CLI, model and server kept:
    references hold the id), `remove_models` (every name found before any is removed, each
    with the default on it, reported to `cleared`), `choices` (the one place that computes what
    a CLI can run: its aliases and list by the `listing` given, its configured models, whether
    `other_name` is offered and `read_again` may help (`ModelList.fixed`); kept nowhere),
    `defaults` (each default as shown), `check_default` (the one reading of a typed name, saving
    nothing: the CLI known and installed (`shutil.which` on the agents' PATH), the list read, a
    configured model of that CLI unless the name is also a built-in one, another CLI's refused,
    else a built-in name by `model_check.verdict`), `set_default` (`check_default`, then the
    row: the command and the page's Other name), `set_default_ref` (a row picked, by
    `state.ModelRef`), `clear_default`, `worker_start` (a worker's `spawn_worker(model=…)`:
    `_name_cli` picks the CLI, the given one or the session's, else the one other installed CLI
    that has the name, other lists read only on a miss; then `session_row` and `start_model` as
    for a session, the source `supervisor`), `cli_models` (`list_models`: `choices` by CLI, a name
    each, `starts_on`, `blocked` by `check_launch`; asks no server; the lists of a
    `model_lists.Lists` read at once first). A name a kept list (`model_lists.Lists`) lacks
    reads that list anew before `check_default`, `check_start` or `_name_cli` refuse it or
    pick another CLI for it (`_listed_with`); a plain `Listing` (the launch window's, while
    the human types) is read nothing again. Each refusal is a one-line
    `Refused` (with the probe's hint) and its `field` (`name`, `address`, `key`, `cli`,
    `server`, `model` or ""), set where it is raised, which the page shows it under and the
    CLI ignores; `model_servers.ProbeError` has one too. A server's key is the file
    `<LADO_HOME>/model-servers/<id>/key` (`key_folder`, `KEY`), written and removed by
    `project_secrets.write_at`/`remove_at` and read by `server_key` (no link, a regular file);
    a server has a key exactly when the file is there (`has_key`). `kept_keys` is every
    server's key but one LADO refuses to read: what a hook's server half in `lado server`
    takes out of an error's text (`agent_api._launch`). `lado doctor`'s `Model
    servers` line (`doctor.check_model_servers`) probes the saved servers at once in threads,
    names each configured model on a server that answered with a list lacking its model,
    checks each key file's mode (600) and names the folders of `model-servers/` of no saved
    server as left over; it only warns, and reads lado.db as it is; its `Default models` line
    (`check_default_models`) reads those probes. For a launch: `start_model` (what an agent
    starts on, reading lado.db only), `session_row` (a name given, as `check_default` reads it),
    `check_launch` (the refusals that need no request), `check_start` (those and the list or the
    server), `way_out` (a refusal's tail by where the model came from), `agent_servers` (the
    servers of an agent's config) and `shown` (a model as its CLI names it, by its entry, read
    now). `lado.runtime` imports the module in the launches only: it brings the HTTP client, and
    every hook process imports `runtime`.
  - `lado_home.py`: where `LADO_HOME` is (`path()`, the variable, else `~/.lado`) and how
    it is made (`made()`, 700), the standard library only: `state.home_path` and
    `state.home` are these, and `lado mcp`'s front finds its cache by them without loading
    `state`.
  - `state.py`: SQLite state in `~/.lado/lado.db` (`LADO_HOME` overrides the directory;
    `home()` makes it 700, `close_home()` closes the user's open one for `lado start` and
    `lado server`, `open_lock()` makes each lock file of LADO's 600, and a new lado.db is
    made 600 before SQLite opens it, so its `-wal` and `-shm` are too; no umask is changed);
    a session's model as a `PowerTable` (rows of `LEVELS`, each a `PowerRow` of a CLI and a
    model, built-in, external by `model_id` or `""` for the CLI's settings; one JSON document in
    `sessions.power`, the format the user's and the project's tables will reuse; `from_json`
    never raises, anything else is `unreadable`); the human's model servers and configured models (schema 38:
    `model_servers` and `models`, each name unique by its `casefold` in `folded`, a model's
    server by its id with a foreign key; `NameTaken`; no key, which is a file of
    `model_settings.py`),
    in WAL mode with `synchronous = NORMAL`: a commit holds the write lock without waiting
    for an fsync, so a busy disk does not keep the other writers past their busy timeout
    (`BUSY_TIMEOUT`, 10 s, every connection's; a stop waits for it too, `loop.stop_ceiling`).
    Only a holder of `_making` (an exclusive flock on `LADO_HOME`) switches `lado.db` to WAL
    (`_to_wal`, retried on "locked" for `WAL_RETRY` seconds) and makes its tables: two
    processes switching a new database at once fail with `SQLITE_IOERR_DELETE_NOENT`
    (LAD-423). `_opened` takes a database without the lock only when it is in WAL at
    `SCHEMA_VERSION`; any other it opens again under the lock. `_open` and `migrate()`
    never switch. A `sqlite3.Error` while opening `lado.db` or making its tables (`_open`,
    `_to_wal`, `_opened`) is
    raised with its type and message unchanged and notes (PEP 678, `_noted`) each starting
    `lado.db:`: SQLite's extended name and code (Python 3.11+, else that this Python does
    not give it), the step that failed with the path and, for the switch to WAL, the time a
    lock was retried, the
    `lado.db`, `-wal` and `-shm` files (missing or their size), and the processes that have
    one open (`_holders`: `/proc` on Linux, `lsof` and `ps` on macOS, else "not known
    here"), each command line with its absolute paths by their last part and cut at 160
    characters (`_shown`). They are built only on a failure, never raise (a failing part says `unknown`),
    and reach the error journal's traceback; Python 3.10 keeps them in `__notes__` without
    printing them.
    Schema changes: bump `SCHEMA_VERSION`, add a step to `MIGRATIONS` and update
    `tests/agent_helpers.previous_schema` (it undoes the last step). `state.transaction()`
    gives the calls of its thread one connection, a call's own transaction a savepoint of
    it, commits at the block's end and rolls back on any exception; `state.kept_connection`
    keeps one connection for its thread's calls outside a transaction (the session's passes,
    the keeper's look), each call still checking the schema and that `lado.db` is the file
    it opened, and leaving no transaction behind; `state.after_commit`
    holds an effect outside lado.db (tmux typing in `runtime.hand_over` and
    `runtime._sweep_sent`, the agent's config folder at its end, a read-only agent's
    baseline) until its commit, and runs it at once outside one; a hook event's writes use it
    (schema 46: `agent_requests` keeps the server's answered hook events by session, agent,
    launch, id and kind, `store_request`, `stored_request`, `request_row` (with its state
    and `at`, for a long call's poll), `prune_requests`;
    `agents.turn_at`, the latest turn's start). A launch marked refused is the agent's
    latest `hooks_refused` event with no `spawned` after it (`mark_refused`, one
    transaction: the event, `waiting`, its pending and sent messages failed; `refused_reason`,
    `refused_reasons`, `fail_if_refused`); `take_pending` and `sweep` take nothing for it. `state.connect()` never migrates: it makes a missing lado.db, and another schema version (older, newer,
    incompatible) is a `state.SchemaError` with nothing changed, so no hook, `lado mcp`,
    session loop or UI server can migrate under a running session; its text comes from
    `state.schema_refusal` (kind and words), which `lado doctor` reads too
    (`read_schema_refusal`, read-only). Only `state.migrate()` applies `MIGRATIONS`, called
    by `runtime.migrate_if_safe` (the CLI before each command but `mcp`, `hook`, `loop` and
    those of `cli.NOT_MIGRATING`), which refuses while a session runs (not stopped, tmux
    session alive on this socket: `runtime.migration_due`, also the doctor's `lado.db`
    line), names them and asks for `lado stop --all`,
    and by `runtime.stop_session` and `stop_all` (`lado stop`, docs/cli.md), all through
    `runtime._migrate`. Before its first step, inside its write lock, `migrate` copies
    lado.db by SQLite's backup API (`state.copy_db`; a connection of its own reads it;
    `self_update.restore` does the same from a read-only, immutable source) to
    `backups/lado.db.schema-<N>` (N the schema before; `.tmp`, then a rename), then removes every other `lado.db.schema-*` (one it cannot
    stays, no failure) and leaves files of other names (the `lado.db.<version>` of a `lado
    update` of 0.42 and older); it is the only copy LADO makes. It returns a `Migrated`
    (before, after, backup), which `_migrate` says on stderr (`lado: upgraded lado.db from schema N to M; its backup is
    <path>`, a container's `docker logs`). A backup it cannot write is `BackupFailed`,
    nothing migrated, a `LadoError`; a step that fails is `MigrationFailed`, the
    transaction rolled back, `runtime.MigrationFailed`: one message with the backup and the
    way back (in a container the image of the version run before,
    `ghcr.io/ladohq/lado:<that version>`, on the same home volume, else the LADO you had
    before) and `lado bug-report`, its cause journaled by `cli.main`, no traceback
    (openspec capability schema-migration). A LADO upgraded in
    place under a running session: that session's hooks write the SchemaError's text
    (`lado stop --all`, then `lado start`) to `hooks.log`, its tools return it as their
    error, its loop ends with it in `loop.log`, and the UI server answers 503. An older
    LADO refuses a newer database and asks to upgrade; the CLI prints the SchemaError. A message counts its pastes
    (`messages.attempts`) and can end `failed` (`messages.failed_at`); an agent keeps when
    its latest hook ran
    (`agents.seen_at`). From schema 13 a message has a `kind` (`message` or `question`),
    a question its `choices`, `free_answer`, `question_state` and `answered_by`, an answer
    or dismissal its `reply_to` and `choice`, and the human's message to an agent its
    `reply_state`: `replied`, `reminded` (one reminder sent, the verdict waits for its turn)
    or `missing`, set by `check_replies` (docs/design/agents.md). From schema 40 a message
    has `read_reminded`, set once `check_unread` reminded its recipient of its text left
    unread (and by the migration on every message there). The `events`
    table records what each agent did (`spawned`, `status` changes via `set_status`,
    `mcp_ready`, `finished`, `turn_error` with the error, `ended` with why its process
    ended by itself, `blocked` with what its CLI asks the human before any hook) and what happened to each flow run (`flow_start`, `flow` transitions,
    `flow_end`, `flow_cancel`, `flow_set`, `gate_open`, `gate_answer`; their `run` column
    names the run) and the session's `session_stop`, `session_resume` and `session_gone`
    (a stop or resume found its tmux gone: written by `state.stop_session(gone=True)` in
    the stop's transaction, before the agents go, only for a session not stopped yet, at
    its last sign of life, `state.last_alive`: its agents' latest `seen_at`, else its
    latest event; the `session_stop` follows). The `notes`
    table keeps every note a run's step reported (`flow_advance`, a gate's answer,
    `lado flow-set`'s reason) with the state it was reported from and its kind: a
    `report` is a work state's own or the answer at an approval or choice gate; an
    `override` (a flow-set reason, from the state the run was in; an answer at a loop
    limit, from the state it kept the run out of) is kept but never taken for a state's
    report. From schema 15 a note is the record of its step: `actor`, `outcome` (none for
    a flow-set) and `target`, written by `update_run` from the transition (`state.Noted`);
    `state.run_notes` lists them (the UI's Flows tab). From schema 16 an agent keeps the
    request it waits for, `agents.waiting_for` (docs/design/agents.md; not in the API). Events, messages,
    runs, notes and gates go with their session, which `lado stop` only marks stopped
    (`sessions.stopped_at`) and `lado forget` deletes. How long an
    agent has had its status (`lado ls`, `list_agents`) comes from its latest `status` or
    `spawned` event, how long a run has been in its state from its latest event.
    The `changes` table is the UI's change journal: triggers on `sessions`, `agents`,
    `messages`, `runs`, `gates` and `notes` record each insert, update and delete (kind,
    session, key, op) in the writer's transaction, so no code path reports changes by hand;
    an agent update that changes `seen_at` is none (`AGENTS_CHANGED`: only `state.seen`
    writes it, and nothing else with it; keep it so, since the condition names no other
    column and a trigger stays in `lado.db` as it was made; when the agent has messages that
    failed after its previous hook, `state.seen` also writes `status = status` in its own
    statement, a change, since why it waits, `status_reason`, changes with `seen_at`), and
    each insert drops changes older than
    the latest `CHANGES_KEPT`. From schema 14 `events` is journaled too, key its id, but
    only inserts (`JOURNALED_OPS`) of a flow run's events (`RUN_EVENT`: `run IS NOT NULL`;
    a status event would double the journal); a trigger's condition is in `JOURNAL_WHEN`.
    A new table the UI shows gets its triggers in `JOURNALED`. From schema 17 the
    `marketplaces` table (name, url, enabled, updated_at; `state.Marketplace`) holds the kit
    marketplaces; the `official` row is made with it (in `SCHEMA` and in the migration),
    and its changes are journaled with session `''` (`JOURNAL_SESSION`); the feed sends them
    with a `MarketplaceInfo`. From schema 18 the `kits` table (name, address, tag, commit, folder,
    marketplace, installed_at, updated_at; a CHECK: an address with its tag and commit, or a
    folder) holds the installed kits, journaled the same way (session `''`, an
    `InstalledKitInfo`; each item only its own row and files). From schema 19 a message
    keeps the channel it was handed over by, `messages.channel` (`typed`, `hook_output`;
    NULL while pending and for a message to the human; docs/design/agents.md; not in the
    API). From schema 20 an agent keeps its planned resume after a transient turn error,
    `agents.resume_at` and `agents.resumes` (docs/design/agents.md; not in the API). From schema
    21 the local artifact store's tables `artifacts` and `artifact_records` (each with its
    session, journaled with it; no foreign key to `sessions`: `lado forget` removes them
    through the store first), used only by `artifacts_local.py` through `state.py`'s
    artifact functions, and LADO's `attachments` (a message's or a note's, by position: the
    store's artifact and record ids, no foreign key to them; not journaled), written in the
    transaction of their message (`queue_message`, `add_question`) or note (`update_run`).
    `TO_READ` is the one condition of a message with something to read (a body or an
    attachment), for `read_messages` and `UNRECEIVED`; a `Message`, a `Note`
    (`NOTE_COLUMNS`) and a `Gate` (`GATE_COLUMNS`, its note's) count their `attachments`,
    so only a row that has some asks for them. From schema 22 a gate keeps the note that
    led to it, `gates.note_id` (`GATES_NOTE`): `update_run` writes the note first and the
    gate after it in the same transaction; a gate's attachments are that note's
    (`runs.gate_attachments`, `gate_artifacts`), and `runs.gate_reads` leaves the artifacts
    that note carries out of those the gate reads, so `lado answer` and the UI show each
    once. Schema 23 changes data only (`closed_runs_without_needs`, a callable step of
    `MIGRATIONS`): an ended or cancelled run's snapshot drops `needs`; an open run's stays
    and shows its problem (`runs.SnapshotError`), a snapshot that is no flow's JSON too.
    From schema 24 a message keeps when its turn-end hook printed it, `messages.printed_at`
    (only for a provider with `output_taken_when_printed`; docs/design/agents.md; not in the API).
    From schema 25 an agent keeps whether its role is read-only, `agents.read_only`
    (`AGENTS_READ_ONLY`; written at each launch, resume included; docs/design/agents.md, Read-only roles),
    and the events `repo_changed` (detail: the changes, one per line) and
    `repo_check_failed` (detail: why) are its turns' repository checks.
    From schema 26 a gate and a question (`RECOMMENDATION`, six columns on `gates` and
    `messages`) keep the lead's recommendation: `recommendation_state` (NULL never asked,
    `asked`, `given`, `missing`; `REC_*`), its text, `recommended_choice`,
    `recommendation_disagrees`, `recommended_at` and `recommendation_request`, the id of
    the request from `lado` (NULL for a notice). `ask_recommendation` queues the request
    and marks `asked` in one transaction, `recommend` is one conditional update on an open
    item, every transaction that closes a gate or a question drops its request still
    `pending` (`_drop_requests`), `recommendations_missed` is the lead's turn-end check, and
    the lead's end and a stop mark every `asked` one `missing` (`_missed`). The existing
    triggers journal them: the feed sends the gate or message again.
    From schema 27 the `usage` table (`USAGE`: kind, key, provider, agrees, created_at; no
    session column) holds one anonymous row per counted fact (`USAGE_KINDS`): a session
    added, a resume, an agent spawned (key `<role>@<kit>`, with its provider), its process
    ended by itself, a turn error (key the error's kind), a run started, ended or cancelled
    (key `<flow>@<kit>`), a gate opened (its kind) or closed (its answer, and whether it is
    the lead's recommended choice; none when closed by no answer of the human,
    `GATE_UNANSWERED`: `cancelled`, `overridden`), a question to the human, a message failed or dropped.
    Only `USAGE_TRIGGERS` write it (one per `USAGE_SOURCES` entry, on `sessions`, `events`,
    `gates` and `messages`), in the writer's transaction; the migration fills it once from
    the rows kept (`usage_from_history`, the same `USAGE_SOURCES`), and `lado forget`
    leaves it, so the counts outlive their session. The `spawned` event's detail names the
    role's kit (`spawned_detail`: `role <r>, kit <k>, provider <p>`); an older one is keyed
    `<role>@?`. An agent's provider in `ended` and `turn_error` is its latest spawn's (a
    stop forgets the agent). A trigger stays in lado.db as it was made: a new count, or a
    change of what one reads (`spawned_detail`'s form, `base.error_line`'s), is a migration
    step that makes it again (tests/test_usage.py compares both forms). `usage_summary`
    (a `Usage`: per kind by key, provider, both, and agreement) and `usage_start` are
    `lado stats`'; `usage_counts` the report's.
    From schema 47 a session records the environment its server-side work needs,
    `sessions.environment` (`SESSIONS_ENVIRONMENT`, a JSON object; `Session.environment`),
    written at every start and resume (`runtime.recorded_environment`): `LADO_TMUX_SOCKET`,
    the socket its windows run on, which a hook's server half in `lado server` types on and
    `lado ls`, `lado stop`, `lado attach`, `lado start` and `lado update` look on
    (`runtime.on_its_socket`); the timings set and the tests' `LADO_TEMP_PARENT` when set (a
    key an older LADO recorded there, its agents' mode, is read by no one); and where its agents'
    environment comes from (`agent_env.recorded`:
    `LADO_AGENT_ENV`, `LADO_ENV_DIR`, `LADO_REPOS`, `agent_env.SHELL_BASE`), never a
    secret's value; a key not in it was not recorded. `recorded_sockets` reads the sockets
    read-only on any schema that has the record, a pending migration's too.
    From schema 28 a session keeps an optional title, `sessions.title` (`SESSIONS_TITLE`;
    NULL for none; `state.set_title` stores it as given): a label for the human over its
    name, which stays its identifier. `runtime.check_title` (and `set_title` through it)
    is the one rule of what a title is (trimmed, one line with no hidden character, `text.py`, at most
    `runtime.MAX_TITLE`, 80, characters; empty or equal to the name is none; a bad one is
    refused, never cut), for `lado title`, `PUT /api/sessions/{name}/title` and a new
    session's `runtime.start_session(title=)` (a fresh start's; a resume refuses one) alike;
    `SessionInfo.title` carries it, through the existing journal of `sessions`, and
    `Limits.max_title` the limit.
    From schema 29 a session keeps whether the container's stop stopped it,
    `sessions.resume_at_start` (`SESSIONS_RESUME_AT_START`; not in the API):
    `state.stop_for_container` marks every session not stopped as `stop_session` does, with
    the mark, in one transaction (its `session_stop` detail ends `; the container
    stopped`), `resume_session` clears it in the update that takes the session, and
    `give_up_resume` clears it, stopping a session not stopped (`session_gone` first);
    `resumable` lists the marked and the not stopped ones.
    From schema 30 a closed gate keeps the run's event its closing wrote,
    `gates.closed_event` (`GATES_CLOSED_EVENT`; NULL while open): `update_run` stores the
    first of its events (a `flow` move, a `flow_set`, a `flow_cancel`) in the transaction
    that closes the gate (`_close_gate` returns the gate's id, `_add_event` the event's).
    The migration fills it once for gates closed before (`gates_closed_events`: the run's
    first event after the gate's `gate_answer`); one not found stays NULL.
    `GateInfo.closed_by_event` gives it to the UI, which links the answer's comment to the
    move by it. From schema 31 a gate closed by an answer keeps the note that answer kept
    for the next step, `gates.answer_note` (`GATES_ANSWER_NOTE`; NULL while open, for a
    gate closed with no note, and for every gate closed before, whose answers carried no
    files): `update_run` stores it in the closing's transaction, and
    `runs.gate_answer_attachments` gives that note's attachments, the human's files,
    `GateInfo.answer_attachments` (LAD-86).
    From schema 35 an agent keeps when its window opened, `agents.window_at`
    (`AGENTS_WINDOW_AT`; NULL until `state.window_opened`, which its spawn calls right
    after tmux made the window; the migration sets it to `created_at` for the agents there,
    which run already; not in the API): the session loop's window check waits for it
    (docs/design/agents.md, the session loop).
  - `fingerprint.py`: a read-only agent's git fingerprint (docs/design/agents.md, Read-only roles): `take`
    (HEAD and checked-out branch of its worktree, the session repo's current branch, tags,
    stash, each changed or new file not ignored and not under `.lado/` with its content's
    hash; no copy of a file; all git commands within a budget, `--no-optional-locks`, else
    `FingerprintError`) and `diff` (one short line per change). Only git, no state.
  - `log.py`: `lado log`: a session's messages and events merged into one time-ordered feed.
  - `stats.py`: `lado stats`: the lines of a period's usage (`lines`), from
    `state.usage_summary`, `state.usage_start` and `telemetry.lado_errors`; reads only,
    sends nothing (`cli.cmd_stats` prints them).
  - `loop.py`: the session loop's passes (see docs/design/agents.md): each pass
    `runtime.check_windows`, `check_starts`, `check_turns` (a turn no hook ends) and `sweep`;
    the passes' body (`passes`, the lock held by its caller, `wait_for_lock`) runs in the
    server's thread of each running session (`server/run.Keeper`); `ensure` starts the
    server for a running session without passes when none runs (`server/run.running`: a forced start would wait out its lock), within
    its throttle unless `force` (`lado attach`'s alone, which also restarts a server of
    another LADO version through `server/run.ensure`), and in the server's own
    process wakes its keeper instead; `wait_stopped` waits for a stopped session's loop up to
    `stop_ceiling` (three intervals plus `state.BUSY_TIMEOUT`), returning once its lock is free.
  - `server/`: the UI server, one per `LADO_HOME` (`lado server`, `lado ui`; design and
    rules in [docs/design/ui.md](ui.md), section Server). `auth.py`: the token (written
    whole beside its file and moved over it; `Guard.renew` swaps it in the running server)
    and, for a connection that changes something, the Origin against the request's own
    Host (`Guard.check`), the only place that checks them; `app.py`: the FastAPI app, the API under `/api` (data only
    through `state.py`/`runtime.py`, never migrates the database), the bundle's files, and `index.html` for every other path
    that is a page of the UI (its router shows it); `feed.py`: the change feed behind
    `GET /api/events` (Server-Sent Events): the `Source` of changes (now the `changes`
    journal, read only), one hub per server, `reset` and resume, the derived fields, and
    the end of every stream when the server shuts down (`Hub.close`, called first by
    `app.Server`'s shutdown, as uvicorn waits for open responses before the lifespan's),
    and of the open ones only at a new token (`Hub.end_streams`: the hub stays open);
    `models.py`: the API's models, one form for REST and the stream's items;
    `terminals.py`: an agent's terminal WebSocket
    (`/api/sessions/{name}/agents/{agent}/terminal`) around `lado.terminal`: frames,
    backpressure, close codes, and the open sockets (`OPEN`), which a new token closes
    (`close_all`); a login window's socket also watches it (`watch_login`, every
    `LOOK_EVERY`: its `prompt` frame, and its `ended` frame before the close); the agents, messages, run events
    (`/api/sessions/{name}/events`), gates (with the human's answer), the human's answers
    to one agent's open questions (`POST …/answers`, a tab of the UI's waiting card, all or
    none, through `runtime.answer_questions`; each reply and a gate's answer with the full
    names of the files uploaded for it, `artifacts`), runs and notes endpoints are in `app.py`,
    and the artifacts' (docs/design/artifacts.md, The human's
    side): `GET …/artifacts`, `…/artifacts/{id}`, `…/records/{record}` and
    `…/records/{record}/content[?download=1]`, a session's only (404 else), the human's
    upload `POST …/artifacts?file_name=` (the raw bytes, under `Guard.changes`; it reads no
    more than `artifacts.MAX_SIZE` and a chunk, else 413) and `GET /api/limits` (`Limits`:
    the extension table, the types agents read and the limits the composer checks), through
    `artifacts.py` alone, whose content's headers are one function, `_content_headers`
    (`Content-Security-Policy: sandbox`, `allow-scripts` only for `text/html`, nosniff,
    inline only for `INLINE`, the file's name; `immutable` only on a 200, a missing
    content a 500 with `no-store`); messages, notes and gates carry `attachments`
    (`models.attachment_infos`, built by `artifacts.attached`), and the feed's
    `artifacts` item is an `ArtifactInfo` (`feed.ITEMS`; a new record updates its
    artifact's item by `feed.OWNER`); `GET …/messages` gives a page, `MessagePage {items,
    earlier}`, of the messages a filter takes (`with`, `agent`, the id cursors `before`
    and `after`, the times `since` and `until` by whole seconds via `models.db_second`,
    the latest `limit` or all without it), filtered in SQL (`state.MessageFilter`,
    `state.message_page`); `web/src/messageFilter.cases.json` is the one case table of
    that filter and of the UI's feed rule (docs/design/ui.md, Message windows); a gate's
    model is built by `models.gate_info`, a run's by
    `models.run_info` (its flow from the run's snapshot), for REST and the feed; when
    `runs.flow_of` cannot read the snapshot (`runs.SnapshotError`, the only error they
    catch), both build the item without the flow (no `states`, no `reads`) and name it in
    `problem`, logged once; what
    waits for the human (open gates, open questions, agents in `waiting`: the one "needs
    you") is `state.waiting_items`, only of sessions not stopped (`stopped_at IS NULL`, in
    its SQL), served as `GET /api/waiting` (`models.WaitingItem`) and counted from that same
    list as a session's `waiting` in `models.session_info` (`state.waiting_for_human`), so
    the list and the count cannot differ; whether something moves in a session, its
    agents in `busy`, `starting` or `background`, is `state.working_agents` (a count), a
    session's `busy` (0 unless its status is `running`); an agent's `status_reason` (`AgentInfo`, only
    for an agent in `waiting` or `stopped`) is `runtime.status_reason`, which
    `status_reasons` uses too (`lado ls`, `list_agents`);
    `clones.py`: the New session window's Clone from URL (docs/design/ui.md, Launch and
    session control): `POST /api/remote-branches` (`RemoteInfo`; under `Guard.changes`, as
    it goes to the network with the machine's credentials; `remote_info` with
    `RemoteAsk.project` lists in that project's layer, an unknown project 404 before git
    runs), `GET /api/clone-target`
    (`CloneTarget`: `clone.check_target` of the folder, by default the URL's default
    folder, with the name a session there gets, its `name_state` and the server's provider
    suggestion), and clone jobs: `Jobs`, one per app (`app.state.clones`), each a thread
    of the server running `clone.clone`, in memory only; `POST /api/clones` (`CloneJob`;
    409 while another running job clones into that folder), `GET /api/clones/{id}` (asking
    keeps it alive), `DELETE /api/clones/{id}` (cancels it and waits for its clone to end)
    and `POST /api/clones/{id}/cancel`, the same for the window's `navigator.sendBeacon`
    when its page goes away (a beacon can only POST);
    a sweeper cancels a running job no request asked about for `clone.ABANDONED` seconds and
    drops a finished one after `clone.KEPT`, and `app.Server`'s shutdown cancels every
    running job (`Jobs.close`). A refusal is 400 `CloneRefused` (`message`, `kind`, `hint`);
    a cancelled job has no `error`. With `project` (and `name`, else the URL's) and no
    `path`, `POST /api/clones` clones into the project's folder (`projects.new_repo_folder`
    first; an unknown project 404). `app.py` has the Projects section's routes
    (docs/design/ui.md, Projects): `GET /api/projects` (`ProjectSummary`s by id,
    `launch.project_summaries`: the repositories counted from the disk, the sessions
    running; `[]` without lado.db, none made), `POST /api/projects` (`ProjectNew`, under
    `Guard.changes`: `projects.create`, lado.db made when missing; a refusal 400) and `GET
    /api/project-id?title=|id=` (`ProjectId`, `launch.project_id`: `projects.suggest_id`
    or the typed id, its folder and `projects.check_new`'s refusal; makes nothing; not under
    `/api/projects/`, where any word is an id); `ProjectInfo` (`launch.project_info`, every
    route that answers a project) carries `running`, `overrides` and `unused`
    (`UnusedSecret`), names and reasons only. `app.py` has the rest of a project's repositories:
    `POST /api/projects/{id}/repos` (`RepoNew` → `ProjectRepo`, `projects.add_new`), `GET
    …/repos/{name}/removal` (`RepoRemoval`, `projects.removal`) and `DELETE
    …/repos/{name}` (`projects.remove_repo` with yes; the `ProjectInfo` after), the
    project's delete: `GET /api/projects/{id}/deletion` (`ProjectDeletion`,
    `launch.project_deletion` of `projects.deletion`, names only) and `DELETE
    /api/projects/{id}` (under `Guard.changes`, `projects.delete` with yes; 204), and a
    project's variables: `ProjectInfo.variables` (`ProjectVariable`, by name), `PUT
    /api/projects/{id}/variables/{name}` (`VariableValue`, `projects.set_variable`) and
    `DELETE …/variables/{name}` (`projects.unset_variable`), both `VariableChange` (the
    project after, the running sessions); an unknown project, name or variable 404, a
    refusal 400; the server is the human's and asks no `LADO_AGENT`;
    `launch.py`: what the New session window asks (docs/design/ui.md, Launch and session
    control): `GET /api/folders` (`FolderInfo`: the core's `check_repo`, its `problem_kind` and `hint`, subfolders, the
    default name, whether a session has it and `free_name` (`runtime.free_name`, the name
    itself without lado.db), and `provider`, the core's
    `runtime.suggested_provider` with the server's `shutil.which` (no history read without
    lado.db), a `ProviderSuggestion` of name and reason or none; `scratch` for a missing or
    not-repo folder a fresh start may take; `setup` (`SetupInfo`, `lado.setup.preview` and
    git's author) for a not-repo folder of files, whose default name is then its own;
    `project`, a `ProjectPlace` from `projects.place`, for a folder refused inside a
    project), `GET /api/project-launch?project=&repo=`
    (`ProjectLaunch`, `launch.project_launch`: what the Project way shows, the projects by
    title, the project and repository asked or last used, the default name by
    `runtime.project_session_name`, its state, where a session of the name in no or another
    project is `taken_elsewhere`, `root` (the repository's git root, links resolved, the
    folder its sessions have), the provider and the repository's last session in the
    project; it makes nothing), `GET /api/scratch-target` (`ScratchTarget`: `lado.scratch`'s
    names, folder state and author, the name's state and a provider), `/api/folders/recent`
    (`launch.recent_folders`: the folders of past sessions still there, latest start first, at
    most 10; inside LADO's `projects/` only a repository of the session's project, with
    `RecentFolder.project`),
    `/api/repos-folder` (in `app.py`; `Workspace`, `projects.workspace` and whether it is
    made: where an empty Where starts once it exists),
    `/api/kits` (the kit of each name the lookup takes, the same for every folder; a
    `where` the page still sends is ignored; an invalid one `valid: false`) and `/api/providers` (no provider is marked the default;
    `launch.provider_infos(project)` sets `login_missing` by `logins.refusal` in
    `runtime.agents_env` of the provider over `runtime.agent_layers(project)`, false when those cannot be had, and
    `starts_on_server` for such a CLI that takes a server's whole process and has a saved
    model (LAD-255); `?project=` unknown is 404);
    `provider_check.py`: Settings → Agent CLIs' rows (LAD-163): the last
    `ProviderLogins` of each provider (`launch.provider_logins`, which names the agents
    waiting for a login only while it is missing), kept for the server's lifetime, never on
    disk; `start()` runs one check at a time in a daemon thread, every provider at once
    (`doctor.provider_status`, then `launch.read`) and the login shell once
    (`launch.environment`), each row kept as soon as its CLI is read, a provider whose read
    raises a row with its login `unknown` and why (and the error journal); a `start()`
    while one runs makes one more pass run once after it; `put(row)` keeps an action's
    fresh row, which an older read of the running pass does not replace; `snapshot()` the
    `ProvidersPage` (`ready: false` for a provider never read, `checking`, `environment`);
    `first(timeout)`, the first-run guide's: starts a check unless one started since the
    server did (two callers start one) and waits up to `timeout` for a pass to end (one
    that raised does not count).
    `GET /api/providers/logins` answers it, `POST /api/providers/check` starts a check, and
    the login actions put their row and start one; `GET /api/providers/{name}/model-choices`
    reads the CLI's list from the process's kept lists (`launch.model_list` over
    `model_lists.read`), with `fresh` read now and kept, for `list_models` too;
    `model_entries.py`: the model settings' routes (docs/design/ui.md, Model servers) over
    `model_settings.py`, one per action of the commands: `listing` (asks no server; empty
    with no lado.db), `add_server` (the warnings and notes as lists), `check_server` (the
    form's check before an Add, saving nothing: the name's and the address's refusals, the
    plain-http warning while a key is typed, the probe of the address with the key only
    after Check key, the same-address notes; with `replace`, Change's, the name a saved
    server's and no note of itself), `probe_server`, `remove_server` (with its models only when they are the
    confirmed ones), `check_model` (with the name a save would take, `ModelCheck.name`), `add_model`, `rename_model`, `remove_model`,
    `model_choices` (`model_settings.choices` over `launch.model_list`, kept, `fresh`
    read now; an environment that cannot be read is a list with why; no lado.db made),
    `set_default` (`ModelDefaultSet`: a row by reference, or `typed`), `check_default`,
    `clear_default`; each
    refusal a `Refusal` holding `EntryRefused` (the core's line, hint and field), a 400 in
    `app.py`; a server's probe kept `KEPT` seconds by its id and address for `check_model`
    only (a failed one not kept); the key comes in only in `ModelServerAdd` and `ModelServerCheck`,
    whose routes are in `app.SECRET_ROUTE`;
    `git_entries.py`: Settings → Git servers' routes (docs/design/ui.md, Git servers) over
    `git_servers.py`: `listing` (asks no server; empty with no lado.db), `check` (the add
    form's check, saving nothing: the address's, host name's and git's refusals, which ask no
    server, then the plain-http warning, whether it is saved and `git_servers.hint`), `add`
    (`git_servers.add` with the token of `GitServerAdd`, the saved line, the page's warning of
    a token without a right), `check_saved` (`git_servers.check` by the server's host and port;
    a 404 for no such server, a 422 for a missing token file: `Refusal.status`), `set_author`/
    `clear_author` (the commit author by the server's host and port, the command's line),
    `set_lado_author`/`clear_lado_author` (LADO's own, `PUT`/`DELETE /api/git-author`) and
    `remove` (by the server's host and port); each refusal a `model_entries.Refusal` with the core's page words
    and field; the token comes in only in `GitServerAdd`, whose route is in
    `app.SECRET_ROUTE`;
    `GET /api/sessions/{name}/about` (`SessionAbout`, `launch.session_about`; docs/design/ui.md,
    Session head) is what the session's head shows besides its settings, read anew: `repos`
    (path, public remote, branch; one now), each kit by `kits.find` with its version and
    `source` (`Found.source` when it does not load), and the provider's `ProviderInfo`
    (`launch.provider_info`, also `/api/providers`'s), never in the feed; `app.py` has the session control: `POST /api/sessions` (a new
    session, 409 `Taken` for a taken name; `where` of kind `folder`, `scratch` or `project`,
    each with only its fields (`_where`), the last the CLI's `start_session(None, …,
    project=, repo_name=)` with an unknown project or repository 404), `POST …/{name}/resume`, `GET …/stop-preview`,
    `POST …/stop`, `GET …/forget-preview`, `DELETE /api/sessions/{name}?force=`, all
    through the core, the changing ones under `Guard.changes`; `SessionInfo` carries the
    session's kits, provider, permission mode and without, and how long it ran
    (`ran_seconds`, its closed spans; `running_since`, the start of the open one while it
    runs; `stopped_at`), and whether its agents work (`busy`);
    the Kits page's endpoints are in `app.py` too (docs/design/ui.md, Kits):
    `GET /api/kits/installed` (`InstalledKitInfo`, the installed then the built-in kits;
    with `KitInfo` it shares `KitSummary`), `GET /api/kits/available` (`OfferInfo`),
    `GET /api/marketplaces` (`MarketplaceInfo`) and `GET /api/kits/{name}/remove-preview`
    (`runtime.kit_users`: the running and stopped sessions whose kits name it, with the
    core's lines `lado kits remove` prints);
    under `Guard.changes`, as they change something or go to the network:
    `POST /api/kits/plan` (`PlanInfo`, `kits.plan_add`), `POST /api/kits/install` (the
    plan's `spec` with its tag, and its commit, or a folder's MCP servers: planned again,
    another one is 409), `POST /api/kits/{name}/plan-update` (with `users` and the core's
    `kits.update_line`), `POST /api/kits/{name}/update` (tag and commit, 409 likewise),
    `DELETE /api/kits/{name}`, `POST /api/kits/check-updates` (`kits.outdated`; `newer`),
    `POST`, `PATCH` and `DELETE /api/marketplaces[/{name}]` and
    `POST /api/marketplaces/update` (`update_each`); a core refusal is 400 `Refused`
    (`kits_core`). Without lado.db the lists make none and clone nothing (the official
    marketplace as the table would make it, `marketplaces.UNMADE_OFFICIAL`);
    usage statistics (docs/design/ui.md, Statistics): `GET /api/telemetry`
    (`TelemetryInfo`, `models.telemetry_info`, also `SystemInfo.telemetry`), `POST
    /api/telemetry` (under `Guard.changes`; 409 while the server's environment switches it
    off) and `GET /api/telemetry/preview` (`TelemetryPreview`, `telemetry.preview`);
    the first-run guide's `GET /api/guide` (`GuideInfo`: `guide.now`, the record and, while
    not completed, `GuideFacts`; `telemetry_asked` is `telemetry.state().ask`; a plain `def`,
    its first answer may wait for the login check) and `POST /api/guide` (`GuideAction`,
    under `Guard.changes`: `guide.change`, or `missing`, which `guide.missing` journals; the
    facts follow while not completed, also under `LADO_GUIDE=0`; a bad action, id or marker
    is 422);
    the Report a bug page's `GET /api/bug-report?browser=<line>` (`BugReport`,
    `bug_report.build` with the server's own `ServerState`; a `browser` that is not
    `bug_report.BROWSER_LINE`'s shape is 422; it reads only, so not under
    `Guard.changes`);
    `run.py`: the lock, `server.json` (its `started`, the server's time before its start's
    read of the hooks' queues, holds back the sweep's retyping: `runtime._hold_until`, which
    reads it from memory in the server's own process, `STARTED`), the keeper of the
    sessions' passes (`Keeper`: a look at `lado.db` every `KEEP_EVERY` second, a thread per
    running `server`-mode session under its lock file, bound to its recorded socket and
    timings, `wake` for a start in the server's process; docs/design/agent-api.md), the
    host and port (`--host`, 127.0.0.1 by default;
    `Listening`: the local link, the remote one (the base of the link for another device,
    or none with its `reason`) and the warning for the address taken, by one rule with
    `LADO_PUBLIC_HOST` (`public_host`; an invalid one is in `problems`, printed at the
    start, after its start line like every warning and note of the start) and, for `0.0.0.0`, `network_address` (a UDP route's source address, found at
    each call); in a container, `container=update.in_container()`, `LADO_LISTEN` decides
    (`listen`): the warning for a non-loopback one, else none, and unset or not IPv4 a
    `note`, `CONTAINER_NOTE`, as the port's publication decides who reaches it; `lado ui`
    there prints the link and `OPEN_ON_HOST` and opens no browser; `access`, what a server
    answers on `GET /api/access`, which `lado ui` prints as `From another machine`),
    the background start through `server_start` (`start_background`; a starting server
    tries for its lock up to `server_start.LOCK_WAIT`, 2 s, as a check of the lock holds it
    for milliseconds, up to 50 ms measured on a loaded machine, a server for its life;
    `--started-by`, a loser of the lock exits 0 quietly, a refused start is journaled `server:start`; `lado
    server` by hand is refused with `already_runs`, the way to open, move or stop it),
    `ensure` (`lado start`'s, and `lado attach`'s for a server of another version, which it
    restarts on its address: `other_version`, `restart`; `wait_ready` watches the started server's pid,
    which is no child of this process's; `health` and `access` ask the server past any
    proxy of the environment, `_DIRECT`), `keep_down` (stop and hold the lock:
    update, uninstall, the tests), and stop (`stop` returns once the server's process has
    ended, not only its lock: `_gone` reaps a child of its own and counts another's zombie
    as ended; every stopper waits `STOP_TIMEOUT`, the server's own `SHUTDOWN_LIMIT` plus a
    margin, which is its planned waits `SHUTDOWN_WAITS` plus one: one chain of constants;
    `arm_deadline`, at the server's first stop signal (`app.Server.handle_exit`'s
    `on_signal`, the SIGTERM handler `_exit`), starts the timer of `_overran`, which writes
    the threads' stacks to stderr and `server:stop` to the journal, removes `server.json`
    and ends the process with `os._exit(1)`; `stop_starting` also waits for a server still starting,
    its lock taken and no `server.json` yet, and stops it; `stop_by_hand`, `lado server
    stop`'s, refuses it without `force` while `sessions_needing` names running sessions,
    none when `lado.db` cannot be read), `restart` (`lado ui`'s, for another
    version or address: the start's throttle stamped before the stop and before the lock
    is let go; `NotStopped`), `running` (a `server.json` left with the lock free is journaled
    `server:died` and removed; so does `serve` with one it finds under its new lock; both
    remove a dead server's socket, `remove_dead_socket`, as `lado uninstall` does), server.log's bound (`bound_log` by the lock's holder at its
    start, `housekeeping`'s `bound_log` and `telemetry.kick` every `KICK_EVERY`). Only in a
    container (`update.in_container()`), the sessions go with the server (openspec change
    container-session-restart): `app.Server.shutdown` first sets `app.state.stopping`
    and runs `runtime.stop_for_container` (mark every running session, then kill each
    one's tmux session, close its viewers, remove its config folders; nothing without
    lado.db), before `Hub.close` and uvicorn's wait, so open streams cannot eat Docker's
    grace period, and prints `lado: the container stops: stopped sessions ...` on stderr;
    `serve`, once the socket listens, starts `run.resume_sessions`, a thread that runs
    `runtime.resume_at_start` with the server's start (`run.STARTED`): the marked sessions
    and those not stopped whose tmux is gone and that were last taken before that start
    (`state.latest_take`: the later of `sessions.created_at`, written to the millisecond by
    `add_session`, and its latest `session_resume`, compared as instants), so a start
    under way since, whose tmux session is not made yet, is left to itself; one at a time,
    by `start_session(resume=True, reason=runtime.AT_START)`, a line
    each on stderr (and one per `Started.problems` and `warnings`, as `lado start` prints
    them), a failure given up (`state.give_up_resume`), nothing more once
    `stopping` is set; each session is read again just before its resume (`_to_resume`),
    so one the human resumed from the UI meanwhile is left running, and one whose start
    this process runs at that moment (`runtime.SessionStarting`) is said to run already
    and left as it is. Outside a container
    neither runs. `serve` opens the Agent API's entry first (`open_agent_api`, before the
    UI's port; a refused folder is a `LadoError` with the way out by
    `UnsafeTempDir.kind`), names it in `server.json` (`agent_api`), runs its `watch` beside
    `housekeeping`, has `app.Server`'s shutdown call its `stopping` first, and closes it
    in its end; once uvicorn's startup is done, `app.Server` calls its `serving`, which
    ends the start's throttle (`server_start.up`).
    `agent_socket.py`: the Agent API's entry ([agent-api.md](agent-api.md), "The entry as
    built"): `socket_path` (`/tmp/lado-<uid>/api-<h>.sock`, never `TMPDIR`, never
    resolved), `Entry` (`open` checks the folder with `providers/base.own_folder` and binds
    at a temporary name moved onto the path; `ours` by the file's identity; `replace`;
    `stopping`, from which every request is 503 `server stopping` before any check;
    `listen_tcp`, a TCP listener beside the socket on loopback or a private IPv4 address,
    refusing any other host before it binds, which no path of LADO calls, only the tests'
    server; `close`, of both), the handler (a thread per connection, `READ_TIMEOUT`; the checks of route,
    version (`served`), token, length (`MAX_BODY`, the route's own `CALL_MAX_BODY` for a
    call), body and launch, then the seven routes
    over `agent_api` (`POST /mcp/answer` takes any request but a `tools/call`,
    `_request_but_call`, else 400; `POST /mcp/call` a `tools/call` of a tool by its name,
    `_tool_call`, the SDK refusing a name outside the agent's set, with its `file`, `_call_file`, and its optional `environ` (`_Optional`,
    `_environ`: an object of strings or null), under `Lado-Call-Id`, made once per id
    with a repeat's wait, `_once`, 503 `call in progress` or `call not made`; a long call
    of `agent_client.LONG_TOOLS` on a thread of its own, `_in_background`, `_fly`,
    `_landed`, 202 with its id while it runs, `_Running`; both 400 only
    for what the SDK cannot read, `agent_api.Unreadable`), `POST /mcp/operation`, a long
    call's poll (`_mcp_operation`: 200, 202, 409 `restarted`, 404 `unknown operation`, 503
    `operation not read`), and `POST /errors`, a client's error for
    `telemetry.record_client`;
    after the token's signature the agent the request names (`_named`, by
    `agent_token.matches`; a refusal under the request's names with `agent_token.refused`);
    a hook's 401 for its launch's key gone, a hook's 409 version with a valid token of the
    launch it names, and a queued entry so refused mark that launch
    (`agent_api.mark_refused`: `_refuse_token`, `_mark_version_refused`, `_refusal`);
    a `state.SchemaError` the hook's routes answer as one process does, any other 409; a
    hook's `Lado-Age`, `Lado-Wait` and `Lado-Event-Id` as a `_Request`, the events in
    flight by launch and id with a repeat's wait (`_Flight`, `WAIT_MARGIN`) and the answer
    kept in `agent_requests`, shared by a live and a queued event in `_process`; a failure the
    server half could not process, 503 `event not processed`), and `check` / `watch` (every
    `CHECK_EVERY`, the socket made again, a failing folder told once per change, then the
    queues read). The launches' queues ([agent-api.md](agent-api.md), "The on-disk queue"):
    `read_queues` (at the server's start and in `watch`), `_read_before` (a live request's
    launch first, under its lock `_lock_of`), `batch_starts` (a batch dated by its read),
    `_refusal` and `_refuse` (moved aside, `QueueRefused`), `_apply` (`FAILED_READS`) and
    `_notice` (`state.SERVER_UNREACHABLE`, one per agent and outage, `QueueFull`) of the
    entries that tell of an outage (`_told`: their cause `unreachable`, or late or starting
    for over `WAITED_LONG`). `static/`:
    the built bundle, git-ignored. A session's status (`lado ls`, the API) comes from
    `runtime.session_status`, how long it ran from `runtime.session_time`: spans from its
    `created_at` or a `session_resume` to the next `session_gone` or `session_stop` (an end
    before its start makes nothing), by the events' ids, read with one query by kind
    (`state.span_events`); the open span of a running session (or `loop_down`) is
    `running_since`, and one whose tmux is gone ends at `state.last_alive`, as the
    `session_gone` a stop or resume then writes, so its time stays the same.
- `web/`: the web UI (React, TypeScript, Vite). `openapi.json` and `src/api.gen.ts` are made
  by `make web-types` and committed. `src/attachFiles.tsx` is the human's files in one
  module (attach by the server's limits, paste, drop zone, chips, upload, `AnswerBox`), used
  by the composer and the waiting card's fields (docs/design/ui.md, Files in the composer).
  `src/attempts.ts` is the store of actions without an answer, held by the live store;
  `src/closedRefusals.cases.json` is the one table of the core's refusals its Retry takes as
  closed, for vitest and `tests/test_closed_refusals.py` (docs/design/ui.md, A lost connection).
  The New session window (docs/design/ui.md, Launch and session control) is `src/Launch.tsx`
  (the dialog, its requests, the footer and the draft), `src/LaunchWhere.tsx` (Where's
  combobox and each way's fields), `src/LaunchTeam.tsx` (Team's summary and fields),
  `src/LaunchSetup.tsx` (a plain folder's set-up panel, the core's quoting ported),
  `src/LaunchProject.tsx` (Project…), `src/LaunchModel.tsx` (the Model field),
  `src/sessionName.ts` (the session's name beside Task: from the task, else the place, a typed
  one kept; pure), with `src/sessionSlug.cases.json`, the one table of names its `slug` and the
  core's `runtime.slug` make, for vitest and `tests/test_session_slug_cases.py`;
  `src/InfoTip.tsx` is the one info button.
- `tests/`: pytest tests; `tests/integration/`: integration tests with a fake agent;
  `tests/ui/`: UI end-to-end tests in a browser; `tests/live/`: live tests with real agent
  CLIs; `tests/js/`: Node tests of the OpenCode-family plugin; `web/src/*.test.tsx`: the
  UI's unit tests (vitest).
  `tests/agent_helpers.py`: isolation guard and polling shared by integration and live tests.
- `scripts/check_lock.py`: the Makefile's machine-wide test-run lock (docs/testing.md).
  `scripts/check_groups.py`: `make check`'s test groups, one after another (docs/testing.md).
  `scripts/smoke_ci.py`: a cell of CI's job `smoke` and of the Windows probe's smoke
  (`run`), a cell of CI's job `container` (`container`), and the CLIs' pins (docs/testing.md);
  standard library only.
  `scripts/release_check.py`: the Release workflow's check that a final release is the code
  of its last release candidate but CHANGELOG.md, its own checklist
  `docs/releases/X.Y.Z.md` and the version lines (docs/release.md); standard library only.
  `scripts/check_telemetry.py`: the Release workflow's check that the region of
  `telemetry.ENDPOINT` accepts `telemetry.PROJECT_TOKEN` (one `POST /flags/?v=2` of its
  host, no event; docs/release.md); standard library and `lado.telemetry` only.
  `scripts/release_notes.py`: a release tag's notes from CHANGELOG.md for its GitHub
  release, checked before PyPI too, with the release's `docker pull` (docs/release.md);
  standard library only, so it holds the image's name as its own `IMAGE`, kept equal to
  `update.IMAGE` by a test.
  `scripts/stamp_installers.py`: the GitHub release's `install.sh` and `install.ps1`,
  `docker/`'s with their version placeholder line replaced by the tag's version (exactly
  one such line each, a release's version, or it fails and the release is not created);
  standard library only.
  `scripts/rc_check.py`: the human's checks of a release candidate (docs/release.md,
  section 4): `sandbox` (a clean install in a temporary folder, statistics off, removed
  after), `upgrade` (the human's `lado update X.Y.ZrcN`, keeping the final's database in
  `~/.lado-rc/`) and `rollback`; run with `python3`, never `uv run`; `sandbox` and
  `upgrade` end with docs/release.md's checks of every RC and the RC's own section of
  `docs/releases/X.Y.Z.md`; standard library only, nothing of `lado` imported.
  `scripts/secret_dots_font.py`: writes `web/src/secret-dots.woff2`, the font of dots of the
  UI's secret field (docs/design/ui.md, Projects); a PEP 723 script with its own
  dependencies (fonttools, brotli), run as `uv run --script`; the font is committed and the
  web build never runs it.
- `tests/real_clis.py`: what the live and the smoke tests share (isolation, `with_model`,
  the trust dialogs, the agents' processes, the evidence of a failed test).
  `tests/fake_endpoint.py`: the 401 model API of the smoke and container tests, and the
  smoke's scripted servers of three model APIs.
  `tests/leftovers.py`: the processes a test or a test run leaves alive, found by
  `LADO_HOME` or `LADO_TEST_PID` in their environment, killed and named (docs/testing.md).
  `tests/container/`: the container tests (docs/testing.md).
- `docker/`: LADO's image, built from a checkout by `make docker` (`lado:local`) and
  published by the Release workflow for each release as `ghcr.io/ladohq/lado:<version>`
  (`update.IMAGE`; amd64 and arm64, tested before anything is published; `latest` only for
  a final; docs/release.md, The image). `Dockerfile`: Debian 12 (tmux 3.3a, git 2.39),
  Node 26 and npm from the official `node` image, uv from its own, every base pinned by
  digest; the `node` stage is the one source of the image's Node major (the container
  tests read it, and `tests/test_docker.py` fails naming the file and line of a text that
  names another); LADO from the one wheel of the build context (`Dockerfile.dockerignore`, an
  allowlist: `dist/lado-*.whl`, `profile.sh`, `entrypoint.sh` and `mise.toml`; the image
  holds no key or login of anyone's), the
  four agent CLIs at
  `smoke_ci.py`'s `PINS`, one `ARG <NAME>_VERSION` and one layer each (`CLAUDE_VERSION`,
  `CODEX_VERSION`, `OPENCODE_VERSION`, `KILO_VERSION`; Codex's login is not carried yet;
  each run once at build, its `--version` with a throwaway HOME, so one that does not run
  fails the build),
  programs under `/opt` (the `/opt` folders named only in the build's install lines), the
  repositories' toolchains (below), the user `lado` (uid
  1000 in the image) with its home a volume; `lado server --host 0.0.0.0 --port
  $LADO_PORT` (8765) under tini and `entrypoint.sh` (`/usr/local/bin/lado-entrypoint`).
  The human's workspace is mounted at the host's own path and named by `LADO_REPOS`
  (`/projects` by default), so git's absolute worktree links and LADO's stored paths hold
  on the host too. The entrypoint, at a container's first start (the marker
  `/etc/lado/first-start`), reruns itself as root by `sudo -E` through
  `/etc/sudoers.d/lado-entrypoint`, a rule for it alone; that run deletes the rule and the
  marker first, gives `lado` the uid of `LADO_REPOS`'s owner unless it is 0 (Docker
  Desktop shows a bind mount so) and its gid unless that is 0 (root's group; `usermod -o`,
  `groupmod -o`), `chown -R`s the home when anything there has another owner, writes
  `LADO_REPOS` to `/etc/profile.d/lado-repos.sh` for the agents, and drops back to `lado`
  (`/usr/bin/setpriv`). The root run uses a fixed PATH and gives back the caller's
  (`LADO_ENTRYPOINT_PATH`, as sudo sets its `secure_path`) only after the drop: where the
  entrypoint was replaced the rule stays, and its SETENV must not let a caller choose what
  runs as root. A step of the root run that fails (the rule's removal, `usermod`, the
  home's `chown`) is a warning, and the start goes on. A container that may not become
  root (`NoNewPrivs`, a `CapBnd` without CHOWN, DAC_OVERRIDE, FOWNER, SETGID or SETUID:
  no-new-privileges, `--cap-drop`) or whose `/` is read-only (`/proc/self/mountinfo`:
  `--read-only`) is not sent to sudo: it warns and runs as uid 1000, the agents'
  `LADO_REPOS` the image's default `lado-repos.sh` (`/projects`). `docker run --user root`
  runs its command as `lado` too. Every start then closes `/home/lado` to other users (700,
  as `lado`; a warning when that fails), warns in `docker logs` about a `LADO_REPOS` that is no
  folder or not writable (a probe file), and execs the command. `/opt` stays uid 1000's,
  but for `/opt/uv`, `/opt/uv/python` and `/opt/fallback`, root's (below).
  git's system config has `safe.directory = *` and no credential helper: github.com's token,
  as any git server's, comes from Settings → Git servers (`git_servers.py`), and a `gh` login
  on the home volume reaches neither git nor an agent. The container has no ssh: the ssh
  client is there with no key, no agent and no host keys, so git on an ssh address a saved
  server does not rewrite fails with ssh's own error, which `clone._told` tells (the clone's
  hint in the container). The environment is set twice with the same
  values (`tests/test_docker.py`): in `ENV` for the server and `docker exec`, and in
  `profile.sh`, the image's `/etc/profile.d/lado.sh`, for the agents, whose environment
  comes from the login shell (`LADO_CONTAINER=1`, `PATH`, `CLAUDE_CONFIG_DIR`,
  `DISABLE_AUTOUPDATER`, `LANG`, `LADO_ENV_DIR=/run/secrets`, `NPM_CONFIG_PREFIX`,
  `OPENSPEC_TELEMETRY=0`, `OPENSPEC_NO_UPDATE_CHECK=1`;
  `LADO_REPOS` is the entrypoint's `lado-repos.sh`, read before `lado.sh` by name, so
  `profile.sh` sets `MISE_TRUSTED_CONFIG_PATHS` from it, in the profile only, as the ENV
  cannot follow `-e LADO_REPOS`; no `SSH_AUTH_SOCK`). The repositories' toolchains:
  `make`, `gcc`, `g++` and `libc6-dev` in the first apt layer, and mise at
  `/usr/local/bin/mise`, root's (copied before `USER lado`, so `mise self-update` cannot
  replace it), from `jdxcode/mise` pinned by digest, which Dependabot's `docker` ecosystem
  moves with the other bases. Its system config `/etc/mise/config.toml` is
  `docker/mise.toml`, the image's (a new image replaces it, a home volume needs no change):
  the version files of Go, Java, Python and Ruby besides `.tool-versions` and `mise.toml`,
  not Node's, and no update warning. Its data, config and cache stay at mise's defaults on
  the home volume (`~/.local/share/mise`, `~/.config/mise`, `~/.cache/mise`). The agents'
  base tools are Debian's, in the first apt layer too (`jq`, `ripgrep`, `unzip`, `zip`,
  `xz-utils`, `bzip2`, `patch`, `file`, `rsync`, `sqlite3`, `tree`, `lsof`,
  `netcat-openbsd`; `tests/test_docker.py` names a missing one). The system libraries of
  Playwright's Chromium are a second apt layer of their own: the packages `playwright
  install-deps chromium` installs on Debian 12 (Playwright's `chromium` list), moved by hand
  when a Playwright of `uv.lock` needs another (`tests/container/test_browser.py` goes red),
  without its fonts and xvfb; the browser itself is not in the image (`make browser`, on the
  home volume). openspec
  (`@fission-ai/openspec`), which kits expect, is pinned by `ARG OPENSPEC_VERSION` in a
  layer of its own under `/opt/tools`, not `/opt/agents` (the four of `PINS`); Dependabot
  does not move it. The Python LADO runs on (uv's 3.13) is installed as root before `USER
  lado` (`uv python install --no-bin`) into `/opt/uv/python`, `/opt/uv` root's with it and
  only `/opt/uv/tools` and `/opt/uv/bin` `lado`'s, so no agent changes it (pip refuses it:
  externally managed); LADO's `uv tool install` as `lado` only reads it. `/opt/fallback/bin`
  (root's) links `python3` and `python` to it. `PATH` is the image's programs
  (`/opt/uv/bin`, `/opt/agents/bin`, `/opt/tools/bin`), the system's, then `~/.local/bin`
  and mise's shims, and last `/opt/fallback/bin`: no shim shadows the image's Node 26,
  which Kilo and Codex (`env node`) and kits' MCP servers (`npx`) run on, or its openspec;
  a mise shim with no Python for the folder falls through to the image's python3, so a
  project's `.python-version` (or `mise use -g`) wins.
  An agent's `npm install -g` (`NPM_CONFIG_PREFIX=$HOME/.local`) and `uv tool install`
  (uv's defaults) write under `~/.local`, at any uid the entrypoint gave `lado`; the runtime
  `ENV` points no install at `/opt`, which stays uid 1000's. What the agents are told:
  docs/design/agents.md (the container paragraph). The agents'
  variables are files at `/run/secrets` (`LADO_ENV_DIR`, docs/design/agents.md), never compose's
  `environment:` or `LADO_AGENT_ENV=inherit`, so no value is in `docker inspect`; compose
  binds `${LADO_SECRETS:-/dev/null}` there read-only with `create_host_path: false`: by
  default no secrets, which LADO takes silently (`agent_env.null_device`), and a folder
  `LADO_SECRETS` names but that is missing is refused rather than Docker making it root's.
  Every start, as `lado`,
  writes `LADO_GIT_NAME` and `LADO_GIT_EMAIL` (compose passes both from `.env`) to git's
  global config on the home volume and warns in `docker logs` when git still has no
  identity. compose binds no ssh agent, and the image has no sudo rule but the
  entrypoint's: a `LADO_SSH_AGENT` an `.env` of a version before 0.48.0 still holds changes
  nothing, and the container says nothing about it (only the installer notes it). No
  `group_add`.
  The sessions go with the container (`server/`, above): its stop stops them with a mark,
  and its start resumes them after the migration; tini sends the stop's SIGTERM to `lado
  server`, its one child, and the default grace period is kept (no `stop_grace_period`).
  Both headers say so, with the supervisor's model turn per resumed session.
  `compose.yaml`: the same image, `ghcr.io/ladohq/lado:${LADO_VERSION}` (required, no
  default: the tag of a version never moves, so the image before an update keeps its name;
  `LADO_IMAGE` replaces it, `lado:local` and the tests), one `LADO_PORT` both inside and
  published as `127.0.0.1:${LADO_PORT}:${LADO_PORT}`, the workspace (`LADO_WORKSPACE`,
  else `LADO_PROJECTS`, its name before 0.43.0) at that same path and as `LADO_REPOS`, a
  bind that never makes a missing folder on the host (without either variable `up` refuses
  with Docker's error on `/set-LADO_WORKSPACE-to-your-workspace-folder`; no nested `:?`,
  which Compose v2 on GitHub's runners evaluates even when the outer variable is set), no
  container name; its header keeps the settings in
  `.env` next to the file, updates by the version's `compose.yaml`
  (`releases/download/v<version>/compose.yaml`), a new `LADO_VERSION` and `up -d`, goes
  back by the version before, keeping the newer `compose.yaml`, with a migration's backup (`docker compose down`, the backup copied over
  lado.db by `docker compose run`, `up -d`), and runs a second LADO from a folder of its
  own with its own `.env` (`COMPOSE_PROJECT_NAME`, `LADO_PORT`, `LADO_VERSION`,
  `LADO_WORKSPACE`); the Dockerfile's header gives the same for `docker run`.
  `tests/test_docker.py`'s `header_steps` and `way_back` read them, the container tests
  run them. The users' guide is docs/install.md's `## Docker` (compose first, `docker run`
  short; both headers link to it): `guide_steps` keeps its start, update, way back and
  `docker run` the headers', its `.env` naming every variable compose reads but
  `LADO_IMAGE`, `LADO_SECRETS` and the old name `LADO_PROJECTS`; it removes only its own
  container and `<project>_home` volume by name, and no `prune` is in README.md, docs/*.md or docker/. The Release
  workflow attaches the tag's `compose.yaml` to each GitHub release, which the guide
  downloads from `releases/latest/download/compose.yaml`. The research
  prototype in
  `docs/research/docker-install/` is evidence only.
  `install.sh`, the one-line installer (`curl -fsSL …/releases/latest/download/install.sh
  | sh`), POSIX sh run by dash and bash, every step in a `main` called on its last line:
  the version stamped in it (`LADO_INSTALL_VERSION=`, by `scripts/stamp_installers.py` at
  release; `--version` for the repository's unstamped copy, which refuses otherwise); the
  shell's `LADO_*` and `COMPOSE_*` unset before compose and named at the end; Docker checked
  (missing, no compose, permission denied, a stopped daemon: each its own stop; on macOS
  Docker Desktop started and waited for 120 s; never Docker installed, never `sudo`); the
  folder `~/lado-docker` (`--dir`: `COMPOSE_PROJECT_NAME=lado-<folder>`), refused when a
  container of its compose project was made from another folder (compose's
  `working_dir` label). A fresh install asks from `/dev/tty` (the defaults with `--yes` or
  no terminal) for the workspace and only the git identity `git config --global` lacks,
  picks the first port of 8765–8799 nothing listens on (`nc`, else `lsof`), asks about the
  phone after its warning (Enter no; `--phone`/`--no-phone`) and then writes
  `LADO_LISTEN=0.0.0.0` and `LADO_PUBLIC_HOST` (macOS LocalHostName, WSL's Windows name,
  avahi's hostname, else the address with a
  warning), all `.local`; `.env` holds only variables this header names. A rerun compares
  `.env`'s `LADO_VERSION` with its own (`X.Y.Z[rcN]`, an RC before its final): older,
  `compose.yaml.bak` and only every `LADO_VERSION` line changed; the same, no file
  rewritten; newer or another form, a refusal naming the guide. A rerun keeps a
  `LADO_SSH_AGENT` line, which the way back reads, and notes it as no longer used. Files
  are written as `.new` and moved in place when complete. Then `docker compose up -d`, a
  wait of up to
  180 s for `/api/health` inside the container (before `lado ui`, which would otherwise
  start a server of its own), `lado ui --no-open`'s link printed and opened (`open`,
  `xdg-open` with a display, `wslview` or `cmd.exe /c start` from WSL). Every stop is a
  line `lado install: <what>: <what to do>`. `install.ps1`, Windows PowerShell 5.1 and 7,
  ASCII only, `$LadoVersion = ''` stamped the same way: Docker Desktop checked and
  started, the first `Ubuntu*` WSL distribution (`wsl -l -q` read as UTF-16; never
  `docker-desktop*`) or `wsl --install -d Ubuntu` offered, Docker checked inside it (WSL
  integration), then its release's `install.sh` run there by `wsl.exe -d <distro> -- sh
  -c 'curl … | sh -s -- <flags>'` (`-Yes`, `-Phone`, `-NoPhone`), with the console for
  its questions. All but its `param` runs in a script block of its own (`& { … }`), so
  under `irm | iex`, which runs the text in the human's scope, its strict mode, its
  'Stop' and its functions do not stay in their window; it exits only when run as a file,
  since `exit` would close that window. `install.sh`'s rerun writes `--image` too
  (`LADO_IMAGE` replaced or added), and `--dir` drops a trailing `/`. The Dockerfile's
  allowlist leaves both out of the image.
- `npm/`: placeholder npm package that only reserves the name. Leave it alone.

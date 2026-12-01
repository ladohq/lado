## Context

`lado.github_takeover` (LAD-299, 0.48.0) has two parts:

- `run`: the takeover itself, called by `lado start`/`lado ui` (`cli._take_over_github`), by
  the UI server's start in its background thread (`server.run.take_over_github`, before
  `runtime.resume_at_start`) and by every launch of agents (`runtime.agent_layers`, with
  `make=False`). It reads `GH_TOKEN`/`GITHUB_TOKEN` of the layers, else `gh auth token`,
  probes GitHub and saves github.com, recording the outcome in lado.db's `github_takeover`
  (schema 43).
- helpers `doctor.py` uses: `unused` (the GitHub and GitLab variables set outside LADO,
  by name), `own_login` and `gh_token` (whether `gh` holds a login of its own), `_gh_env`,
  `_words`.

Agents already get no GitHub variable from outside LADO (spec git-servers, "Agents get no
GitHub variable from outside LADO"); their `gh` and git take github.com's token only from
the saved server. So after the takeover goes, the outside login reaches nothing.

## Goals / Non-Goals

Goals: no code path saves a GitHub login LADO found; no record of a takeover; doctor names
the outside login and the way to add github.com; a github.com saved earlier works as before.
Non-goals: the proposal's Out of scope.

## Decisions

### D1. `run` and its three callers go

`github_takeover.run`, `_found`, `_record`, `_done`, `Found`, `Pending`, the outcome
constants and `GH_LOGIN`'s takeover use are deleted; `cli._take_over_github` and its calls,
`server.run.take_over_github` (the background thread keeps only the resume, in a container)
and the call in `runtime.agent_layers` go, with the telemetry key
`server:github-takeover`. Why: the human's decision; a switch or an offer would keep a
second way to get a token (one source of truth).

### D2. The doctor's helpers move into `doctor.py`, the module goes

`unused`, `own_login`, `gh_token`, `_gh_env`, `_words` (and `TOKEN_NAMES`, `GH_WAIT`,
`NO_LOGIN`, `SETTINGS` as far as they are used) become private helpers of `doctor.py`, their
only user; `src/lado/github_takeover.py` is removed. Why: a module named after a takeover
that no longer exists would mislead; doctor is the only reader (only what is used).
`gh_token` keeps its timeout and its "no login" words; a failing `gh` is "no own login" in
doctor, as today.

### D3. Schema 45 drops `github_takeover`

`SCHEMA_VERSION = 45`, `MIGRATIONS[44] = ["DROP TABLE IF EXISTS github_takeover"]`; a new
lado.db is made without the table (SCHEMA no longer creates it); `state.GithubTakeover`,
`state.github_takeover` and `state.record_github_takeover` go. `GITHUB_TAKEOVER_TABLE` stays
as the text of step 42 (the history of migrations must still make schema 43 for an old
database), and `tests/agent_helpers.schema_before` undoes step 44 by creating the table
again. Why: no backward compatibility (#9605), and a table with no reader is a second
source of truth about github.com; the migration's backup gives the way back. Leaving the
table unused was weighed and turned down (#9610).

### D4. doctor's GitHub lines

`check_github_login` drops the `GitHub login` lines (`GITHUB_LOGIN`) and keeps
`GitHub login outside LADO` (`GITHUB_OUTSIDE`). The `gh` info line appends `: add github.com
in Settings → Git servers` when `state.git_server_by_host("github.com")` is None, or there is
no lado.db; a lado.db of another schema (before its migration, after going back) gets no
hint, since doctor cannot read whether github.com is saved there (review F3). The
warn line keeps its text: it already names Settings. Why: the human's #9610, item 2, so a
human who relied on the takeover learns where to add github.com.

### D5. Tests: the patch stays narrow, the takeover's tests go

`tests/conftest.py` keeps dropping GitHub's variables and its empty `GH_CONFIG_DIR`, its
comment now about doctor; the autouse `_no_gh_login` patches `doctor`'s `gh` lookup instead
of `github_takeover.gh_token`; `real_gh_token` goes with its users. `tests/test_github_takeover.py`
is removed. `tests/integration/test_github_login_takeover.py` becomes
`tests/integration/test_github_entry.py`: its github.com and GitHub Enterprise scenarios
(clone, push, `gh` with the entry's token, a removal, the outside login changed) keep their
assertions with github.com saved by `lado git-server add` instead of a takeover, and a new
case shows a fresh `LADO_HOME` saving nothing. Why: those scenarios test requirements that
stay (agents get no outside variable, gh gets the entry's token); only how github.com is
saved changes. The change touches no file of epic LAD-321 (`hooks.py`, `mcp_server.py`,
`mcp_stdio.py`).

### D6. Test layers

- "LADO never saves a GitHub login it finds outside": unit (`tests/test_server_container.py`:
  the background thread runs the resume alone; `tests/test_runtime*`: `agent_layers` with a
  stub `gh` logged in saves nothing) and integration (a real `lado server` on a new
  `LADO_HOME` with `GH_TOKEN` in its environment, a file `GH_TOKEN` in its outside folder
  and a stub `gh` that answers a token: after ready, `lado git-server list` has no
  github.com, `git-servers/` holds no token, server.log has no GitHub line). Red first on
  main: the takeover saves or records there.
- "Taken over by an earlier LADO": integration, in `test_update_process.py` (a schema-44
  database with a takeover record and github.com migrates and keeps the server) and the
  github.com entry's tests.
- "The schema drops the takeover's record": unit, `tests/test_state.py`.
- doctor's lines: unit, `tests/test_doctor.py`.
- The container's own check (`tests/container/test_access.py`) stops waiting for the
  takeover's record before it looks at github.com.

## Risks / Trade-offs

- A new install, or an upgrade straight from before 0.48.0 with `secrets/GH_TOKEN`, has
  agents without GitHub until github.com is added: said in CHANGELOG.md and
  docs/install.md, and by doctor's lines. Accepted by the human (#9610).
- Going back to 0.48–0.49 after this migration: the older LADO's schema check refuses
  schema 45 until `lado update`'s rollback restores `backups/lado.db.schema-44`, which has
  the record, so the older LADO does not take the login over again.

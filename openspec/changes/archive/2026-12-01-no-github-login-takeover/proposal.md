Task: LAD-340

## Why

Every new `LADO_HOME` copies the human's GitHub token onto its disk without asking. On the
first `lado ui`, `lado server` or `lado start` of a folder, and before every launch of
agents, `lado.github_takeover.run` takes `GH_TOKEN`/`GITHUB_TOKEN` of the outside folder,
LADO's secrets or the login shell, else what `gh auth token` prints (the keychain on a
Mac), and saves it as the github.com git server in `<LADO_HOME>/git-servers/<id>/token`.
A trial run, a script or CI on a developer's machine each keep a copy; there is no switch,
only tests patch it off (`tests/conftest.py`). Found while checking the prototype of
LAD-339 on macOS: a trial `LADO_HOME` in `/tmp` got the human's token.

**Root cause.** The takeover was built (LAD-299, 0.48.0) to carry the login agents used
before git servers into the new github.com entry, so an upgrade did not break their push
and pull requests. Its rule, "once per `lado.db`", cannot tell an upgraded database from a
new empty folder, so it copies the token into every new folder too, where there is nothing
to carry over.

The human decided (#9605, #9610): LADO never copies a GitHub token on its own; a git
server's token is only the one the human gives in Settings → Git servers (or
`lado git-server add`), one per server; no backward-compatibility path.

Options weighed:

- A: take the token without asking only where it was given to LADO (its secrets folder) or
  for a `lado.db` upgraded from before 0.48.0; in a new folder offer it on the Git servers
  page. Keeps the first start of a `uv tool install` one click short, but leaves a second
  way of getting a token, a switch, an offer, its record and its tests to keep for good.
- B: as A, the offer for every new folder (Docker too). Same cost, one rule less.
- C: keep the takeover, add only a switch (`LADO_GITHUB_TAKEOVER=0`). Least work, but every
  folder without the switch still gets a copy.
- D (taken, the human's): remove the takeover. One source of a token, the Settings; no
  switch, no record, no offer. Cost: a new install, and an upgrade straight from before
  0.48.0, adds github.com by hand once.

## What Changes

- **No takeover.** `lado ui`, `lado server`, `lado start` and a launch of agents never read
  the GitHub login outside LADO to save it; a new `LADO_HOME` gets no github.com server and
  no token file. The line `LADO took your GitHub login (…) into Settings → Git servers: …`
  and `GitHub refused the token of …` are gone.
- **What was taken over stays.** A github.com server an earlier LADO took over is a saved
  server like one added by hand: kept with its token, login and author.
- **Schema 45** drops the takeover's record (`github_takeover`, schema 43); the copy of
  `lado.db` from before is in `backups/` as for every migration.
- **`lado doctor`** loses its `GitHub login:` lines (taken over from … on …, refused, taken
  over at the next start). Its `GitHub login outside LADO` lines stay; the line about the
  GitHub CLI's own login adds `: add github.com in Settings → Git servers` while github.com
  is not saved.
- **Tests** lose the patch that kept the takeover off (`_no_gh_login` now keeps doctor's
  `gh` lookup off the machine's login); the takeover's tests go, the github.com entry's
  integration tests stay without it, and a test shows a server start with a fresh
  `LADO_HOME`, a `GH_TOKEN` and a logged-in `gh` saves nothing.
- **Documents**: docs/cli.md, docs/install.md (upgrading from before 0.48.0: add github.com
  in Settings), docs/design/modules.md, docs/design/ui.md, docs/testing.md, AGENTS.md's
  layout; CHANGELOG.md a line under `### Changed`.
- A minor version: a schema migration (CHANGELOG's `## 0.49.1 (unreleased)` becomes
  `## 0.50.0 (unreleased)`).

## Scope

- `src/lado/github_takeover.py` (removed; its doctor helpers move to `src/lado/doctor.py`),
  `src/lado/cli.py`, `src/lado/runtime.py` (`agent_layers`), `src/lado/server/run.py`,
  `src/lado/state.py`, `src/lado/doctor.py`;
- tests: `tests/conftest.py`, `tests/agent_helpers.py`, `tests/test_github_takeover.py`
  (removed), `tests/test_state.py`, `tests/test_doctor.py`, `tests/test_server_container.py`,
  `tests/integration/test_github_login_takeover.py`, `tests/integration/test_update_process.py`,
  `tests/container/test_access.py`;
- the documents above; the spec capabilities git-servers, doctor, git-servers-page, and
  container (its "A new container" scenario made lado.db only through the takeover; found
  in CI, #9631).

## Out of scope

- A switch (`LADO_GITHUB_TAKEOVER`) and an offer on the Git servers page: nothing left to
  switch or offer (the human, #9605).
- A hint "connect GitHub" in the first-run guide: not every user needs GitHub; the guide
  already leads to Git servers for the commit author, and doctor and the clone hints name
  the way (the human, #9610). A task of its own on the human's word.
- Using `secrets/GH_TOKEN` (`/run/secrets`), the shell's `GH_TOKEN` or `gh auth login` in
  any other way: they are outside LADO's settings; agents have not used them since 0.48.0.
- GitLab: nothing was ever taken over there.
- The files of session isolation (epic LAD-321): `hooks.py`, `mcp_server.py`,
  `mcp_stdio.py` are not touched.

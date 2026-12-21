Task: LAD-417

## Why

LADO's image (`docker/Dockerfile`) copies Node and npm from `node:22-bookworm-slim`. Node 22
is in maintenance and reaches its end of life on 2027-04-30 (nodejs/Release `schedule.json`);
the image should move to a current LTS before the 0.52.0 release candidate, as the image
does not change during the RC freeze.

Dependabot's pull request #429 (`node:22` → `node:26`, closed) showed what the move breaks
and what it does not. Its CI was red only on the hard-coded major: the unit test
`test_node_22_comes_from_the_official_image` and the container tests'
`startswith("v22.")` (`test_node_and_npx_are_on_the_login_shells_path`,
`test_the_projects_mise_toml_is_trusted_and_node_22_stays_first`), on amd64 and arm64.
Everything else passed on Node 26.14.0: the image built, each of the four agent CLIs ran
`--version` in its build step, `lado doctor` saw them `ok`, and a Claude Code session got
to idle. So the root cause of the red is that the major lives as a literal in several
tests and texts, which a deliberate move has to change together, and nothing tells which
texts still name the old one.

### Options weighed

- A (taken): Node 26. Active LTS since 2026-10-28, maintenance from 2027-10-20, end of life
  2029-04-30: the longest support of the two. CI already builds and tests the web UI and
  the OpenCode-family plugin on `lts/*`, which is 26 today, so the image joins what is
  tested. The pinned CLIs accept it (Claude Code 2.1.295 `node >=22.0.0`, Codex 0.162.0
  `>=16`, OpenCode 1.18.35 and Kilo 7.8.8 declare no engine and ship their own native
  binaries, openspec 1.14.1 `>=20.19.0`), and PR #429 ran them all. Long-term cost: the
  next move is in 2029 (or to Node 28, the next LTS, in 2028).
- B: Node 24. Already in maintenance (since 2026-10-20), end of life 2028-04-30: a move
  again within about 16 months, for no compatibility gain (nothing pinned needs 24 over
  26). Long-term cost: one extra major move.
- C: stay on 22 until its end of life. The move then falls on a later RC or a forced patch
  in April 2027. Long-term cost: the same work later, under time pressure.

## What Changes

- `docker/Dockerfile`: the `node` stage becomes `node:26-bookworm-slim` pinned by its
  current digest (amd64 and arm64 in the one manifest list); the header comment and the
  stage's comment say Node 26.
- The image's texts that name the agents' Node say 26: `CONTAINER_INSTRUCTIONS` in
  `src/lado/runtime.py` (the container note every agent of the image gets),
  `docker/profile.sh`, `docker/mise.toml`, `docs/install.md`, `docs/design/modules.md`,
  `docs/testing.md`.
- The image's Node major gets one source: the Dockerfile's `node` stage. The unit test of
  that stage pins 26 as the one deliberate literal (a Dependabot major stays red there, so
  it is still a conscious move); the container tests compare `node --version` with the
  major read from the Dockerfile; a new unit test fails, naming the file and line, when a
  text of the list above names an image Node other than the stage's.
- `CHANGELOG.md`, `## 0.52.0 (unreleased)`: a `### Docker image` item (the agents in the
  image run on Node 26) and an `### Upgrade` item (packages with native modules that agents
  installed with `npm install -g`, and a repository's `node_modules` built in the
  container, are rebuilt or reinstalled after the update).
- Patch level: no feature, MCP tool, CLI or schema change; it rides in 0.52.0, already a
  minor.

## Scope

- `docker/Dockerfile`, `docker/profile.sh`, `docker/mise.toml`, `src/lado/runtime.py`
  (the container note's text only), `tests/test_docker.py`,
  `tests/container/test_image.py`, `tests/container/test_toolchains.py`,
  `docs/install.md`, `docs/design/modules.md`, `docs/testing.md`, `CHANGELOG.md`,
  `openspec/specs/container` (through the delta).

## Out of scope

- The Node of the machine LADO's agents run on now (the dev container) and of contributors'
  machines: the task moves the image only; this container gets Node 26 when it is rebuilt
  from a released image.
- `.github/dependabot.yml`: it has no `ignore` for node (checked), and a major already comes
  in a pull request of its own (`update-types: [minor, patch]` groups only the rest); nothing
  to change.
- CI's `actions/setup-node` (`lts/*`): already 26.
- Debian 12 (bookworm) as the base: a move to Debian 13 changes tmux and git, a task of its
  own; `node:26-bookworm-slim` exists, so Node does not force it.
- `web/package.json` `engines` and contributors' Node: the build accepts 22.12+ and 24+;
  BACKLOG's entry on Node 22.22 for the web tests stays as it is.
- Old texts under `docs/research/`, `docs/superpowers/` and `openspec/changes/archive/`:
  records of their time, not changed.

## Acceptance criteria

- AC-1: `docker/Dockerfile`'s `node` stage is `node:26-bookworm-slim@sha256:<digest>`
  `AS node`, with the digest of the tag's current manifest list; its comments say Node 26.
- AC-2: `make docker` builds the image (each CLI's `--version` step passes), and in a
  container of it a login shell's `node --version` starts with `v26.` and `npx --version`
  answers.
- AC-3: the unit tests pin the stage's major to 26, the container tests compare with the
  major read from the Dockerfile, and a unit test fails naming the file and line when one of
  the listed texts names another image Node; probe: a text changed to `Node 22` makes it
  fail (temporary, not committed).
- AC-4: no text of the list in What Changes says Node 22 for the image (`grep`).
- AC-5: `CHANGELOG.md` has the two items under `## 0.52.0 (unreleased)`, by
  docs/release.md's rules.
- AC-6: `make lint`, `make test`, `make test-container` locally where Docker runs (else said
  so in the build report), and CI green including the container cells on amd64 and arm64
  and the smoke (`ci-ok`).

## Impact

- The image: Node 26 for the agent CLIs, `npx` and kits' MCP servers. A user's repository
  that needs Node 22 runs it through `mise exec node@22 -- ...`, as for any other Node.
- Version: patch level, in 0.52.0.
- Providers: all four CLIs run on the image's Node; none of their code changes.
- A delta of the capability `container`: the image's Node is 26.

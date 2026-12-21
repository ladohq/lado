"Listed texts" below: `CONTAINER_INSTRUCTIONS` in `src/lado/runtime.py`,
`docker/profile.sh`, `docker/mise.toml`, `docs/install.md`, `docs/design/modules.md`,
`docs/testing.md`. Every gating check's exit status is read, never through a pipe. A probe
is a temporary edit, never committed.

## 1. The image

- [x] 1.1 `docker/Dockerfile`: `FROM node:26-bookworm-slim@sha256:<digest> AS node`, the
  digest from `docker buildx imagetools inspect node:26-bookworm-slim --format
  '{{json .Manifest.Digest}}'` (the manifest list, both architectures); the header's "the
  image's Node 22 stays first on PATH" and the stage comment "Node 22 and npm from the
  official image" say 26 (AC-1).
- [x] 1.2 The listed texts say Node 26 where they name the image's Node; `grep -rn "Node 22"`
  over them and `docker/` finds nothing (AC-4).

## 2. One source of the major

- [x] 2.1 `tests/test_docker.py`: a helper that reads the major from the `node` stage
  (`node_major()`); `test_node_22_comes_from_the_official_image` becomes
  `test_node_26_comes_from_the_official_image`, pinning `node:26-bookworm-slim@sha256:`
  (the one deliberate literal); the docstrings that say Node 22 say 26 (AC-3).
- [x] 2.2 `tests/test_docker.py`: a new unit test over the listed texts: every
  `Node <digits>` that names the image's Node (the listed lines of each file; mise's
  examples such as `node@20` and "Node 20" in a `mise exec` example are not the image's,
  so the test matches the image's phrasings, e.g. "image's Node <n>", "Node <n> and npm",
  "Node <n> runs", "on the image's Node <n>") equals `node_major()`; a failure names the
  file and line. Probe: change one text to `Node 22`, the test fails naming it; undo
  (AC-3).
- [x] 2.3 `tests/container/test_image.py` and `tests/container/test_toolchains.py`: compare
  `node --version` with `f"v{node_major()}."` (imported from the unit test's helper or a
  shared one in `tests/`), the toolchain test renamed `..._and_the_images_node_stays_first`;
  docstrings without "Node 22" (AC-2, AC-3).

## 3. Users

- [x] 3.1 `CHANGELOG.md`, `## 0.52.0 (unreleased)`: under `### Docker image` (add the group
  in docs/release.md's order) an item that the agents in the image now run on Node 26, the
  current LTS, and a repository's other Node goes through `mise exec`; under `### Upgrade`
  an item that packages with native modules installed with `npm install -g` in the container,
  and `node_modules` built there, need a reinstall or `npm rebuild` after the update (AC-5).

## 4. Checks

- [x] 4.1 `make lint`, `make test` green (AC-6).
- [x] 4.2 `make docker && make test-container` where Docker runs; in the container `node
  --version` is `v26.…` and `lado doctor` shows the four CLIs `ok`. Where Docker does not
  run, the build report says so and CI's container cells stand for it (AC-2, AC-6).
- [x] 4.3 `openspec validate image-node-26 --strict` and the trial archive of
  `.lado/sdlc.md`, Checks.
- [x] 4.4 CI green: the container cells on amd64 and arm64 and the smoke (`ci-ok`) (AC-6).
- [x] 4.5 Findings on the way go to `BACKLOG.md` in a commit of their own. (None found.)

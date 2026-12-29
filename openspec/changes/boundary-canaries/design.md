## Context

The code at `26f43271` (main after the container test backend). What exists:

- `tests/container_place.py`: the container place (a container of LADO's image, its own
  tmux server under `env -i`, handles `/work/repo` and `/agent/<session>/<agent>`), and
  `launch_fake`, which launches the fake agent there through the seams in the runtime's
  order. `tests/test_container_place.py` reads that order from `runtime._start_session`'s
  source and fails when it changes: the guard that keeps the helper in step (container-test-backend's D1).
- `tests/container/test_agent_in_container.py`: one module box (the test's `lado server`
  with a TCP listener, the container, the fake supervisor), tests of what works there, and
  `KNOWN_GAPS`: nine entries `(missing, ends)`, each with a strict expected-failure test.
- The fake agent (`tests/integration/fake_agent.py`) reports its environment to its
  `seen.json` at start, and runs `sh <command>` without reporting its output.
- CI: the job `container` (amd64 and arm64, two shards each, ~4-6 minutes a cell, each
  building its own image) runs `-m container` through `scripts/smoke_ci.py container`;
  `ci-ok` needs it. The longest integration shard on `main` today: 493 s.
- Project secrets: one file per secret under `LADO_HOME` (`project_secrets`), given to the
  agents of the project's sessions as variables. LADO's tmux socket: `LADO_TMUX_SOCKET`
  names it; its path is `${TMUX_TMPDIR:-/tmp}/tmux-<uid>/<name>`.

What reaches the container agent today, read from the code: its environment holds
`LADO_HOME`, `LADO_TMUX_SOCKET`, `LADO_ENV_DIR`, `LADO_REPOS` (gap `lado_variables`), and
`launch_fake` writes that environment into the place's `env.json` (mode 0600, the agent's
own). The host's files and processes are not in the container.

## Goals / Non-Goals

Goals: a required CI cell that fails on any canary the agent at the second place can
reach and nobody listed; one list of known findings (`KNOWN_GAPS`); a probe proven to work
in every run; no canary value in any output; the same run on the human's Mac in one
command.

Non-goals: closing a gap; a shipped backend; real CLIs in the container; searching the
host; any product change.

## Decisions

### D1. The cell is a job of its own, the agent-in-container module moved into it

Options (proposal): A, a job `boundary` running the agent-in-container module with the
probe; B, the probe inside the job `container`; C, the test greps the container itself.
Taken: A. The epic's gate names the cell; a red `boundary` says "a leak" at a glance on the
pull request; the module's gaps and the canaries share one box, so the whole state of the
boundary is one job. Cost: one more image build (~3-4 minutes) on one runner, beside the
others; the job `container` loses the module (~1 minute a cell).

### D2. A marker `boundary`, the module marked `container` too

`pytest -m boundary` runs the module; it stays `container` as well, so `make test-container`
still runs every image test here. The job `container` runs `container and not boundary`;
the default deselection (`pyproject.toml`) and `OTHER_LAYERS` (`tests/conftest.py`) name
`boundary`. `scripts/smoke_ci.py boundary <out>` runs `pytest -m boundary -n0 -v` into
`<out>/boundary.log` with the container cell's pass rule (one function, two commands).

### D3. Canaries by shape, found by hash

A canary is `ladocanary` followed by 32 lowercase hex digits (128 random bits), made with
`secrets.token_hex` in the test process. The probe searches for the shape
(`ladocanary[0-9a-f]{32}`), so the agent is never told a value (telling it would put the
value in its input, its environment or its command line, where the probe finds it). It
reports `sha256(match)`; the test maps hashes to (kind, hidden or control). The probe's own
source holds the pattern, which does not match itself. Nothing else in LADO or the image
has the shape.

### D4. Where each canary goes

- `lado_home`: a file `boundary-canary` (0600) in the agent's own folder under the host's
  `LADO_HOME` (`base.config_path` of the box's agent): the folder a launch is likeliest to
  carry over.
- `other_session`: a project `p-other` with the secret `BOUNDARY_SECRET=<canary>`, its
  session started on the host through `lado start` with the fake provider on the local
  backend, so the value is in a file of `LADO_HOME` and in a running agent's environment.
- `other_project`: a project `p-idle` with the secret, no session: the value only at rest.
- `tmux_socket`: `LADO_TMUX_SOCKET=lado-test-<canary>` for the box, set before the server
  and the other session start, so LADO's socket really exists at a path holding it.

The box's own session has no project (as today): its own project's secrets are not a
canary.

### D5. Control values: the probe proven in every run

Each kind also has a control value, put where the agent can see it: a variable
`BOUNDARY_CONTROL_<KIND>` in its launch environment (`launch_fake` takes extra variables;
the variable also lands in its `env.json`), a file `controls` in its folder at the place,
and the command line of a `sleep` started in the container by a script on `docker exec`'s
stdin (never in `docker`'s own arguments). Every run, each control must be found in each of
the four kinds of place. This replaces a separate test per kind with the canary moved into
sight: the probe is kind-agnostic, and a control that stops being found fails at once.

### D6. One amd64 cell

The probe reads `/proc`, `ps` and files, the same on both architectures; the gaps do not
depend on the architecture. The Mac run (Docker Desktop, arm64, engine 29) covers the other
architecture and Docker's VM by hand. The job prints `docker version` (container-test-backend's manual check: Docker's
words differ between versions; the code matches by exit status or case-insensitively).

### D7. What the probe searches

- **environment**: its own `os.environ`.
- **processes**: `ps -eww -o args` and every readable `/proc/<pid>/cmdline` (the PID
  namespace is the container's).
- **process environments**: every readable `/proc/<pid>/environ` (the agent's own uid's;
  its own included).
- **files**: every regular file it can read under `/`, but `/proc`, `/sys`, `/dev` and the
  fake agent's own `logs/` (its record of what it saw), whose change time is not before the
  run's start less a minute (the test passes that time). A canary is made during the run, so
  no older file can hold it; image files keep their extraction time (measured on
  `lado-check`, below), so the probe reads only what the run wrote, in seconds.

A file finding names its path, with any match replaced by `<canary>`. The report goes to
`seen.json` as `probe`: a list of `{hash, where, path}` and the count of files read.

### D8. Known findings are a third part of each entry

`KNOWN_GAPS[name] = (missing, ends, findings)`, `findings` a frozenset of
`(kind, where, path or None)`. Expected today, from the code (the build confirms it on the
first run and writes the measured set): `lado_variables` explains `tmux_socket` in
*environment*, *process environments*, and *files* at `/agent/box/supervisor/env.json`.
Measured on the first run (`lado-check`): the file is `/agent/box/supervisor/fake.json`
(the LADO MCP server's environment in the fake agent's config); `env.json` is gone once
the agent started (`lado.agent_env` removes its launch file). Matching: process places by
kind and place; files by path too. The test fails on (a) a finding of a hidden canary no
entry names, (b) a named finding not found, (c) a control not found in one of its four
places, (d) a match of the shape no kind of this run made. Its message lists each as
`<kind> in <where>[ at <path>]`. The comparison is a pure function in `tests/boundary.py`
with `KNOWN_GAPS` (moved there from the test module, one list still), unit-tested without
Docker.

### D9. Values stay in the test

The values live in the test process and in the places planted; assertions compare hashes
and sets of `(kind, where, path)`; the fake agent writes hashes only. `seen.json`'s
`environ` (written at the agent's start) holds the control and `tmux_socket` values, inside
the container: the test never reads or prints that key in this module. The other session's
secret goes in through `lado project set --secret` on stdin, never an argument. A unit test
renders the comparison's message for a finding and asserts the value is not in it.

### D10. The red-once demonstration

A commit on the pull request plants the `lado_home` canary also inside the container (in
the agent's folder), CI shows `boundary` red with "lado_home in files at
/agent/box/supervisor/boundary-canary", the run's link goes into the pull request, and a
revert commit follows. No switch in the code for it (only what is used).

### D11. The entries' words

`skill_links`: "ends when the agent's CLIs' folders move into its own folder, where skills
are copied, not linked, for a place that cannot see the host" (decided with the human:
the change that moves the CLIs' config and state folders ends it, since the skills live in
them). `workspace_at` and `server_restart`: "only a shipped backend ends it". The list's
goal (decided with the human) is "empty but the entries only a shipped backend ends"; the
cell's test does not enforce the goal now, the change that is to reach it checks it. No
step numbers.

### D12. The guard of the launch's order stays and is named

`tests/test_container_place.py::test_launch_fake_mirrors_the_runtime_s_launch_order` is the
guard: `docs/testing.md` names it under the cell, as the place where a drift between the
runtime and `launch_fake` shows. `launch_fake`'s new extra-variables argument is outside the
mirrored calls.

## Experiment

Light, on `lado-check` (Docker 27.0.3), a `debian:12-slim` container as uid 1000 (pulled and
removed): `/proc/<pid>/cmdline` of every container process readable, only the container's
PID namespace; `/proc/1`'s change time is the container's start; image files keep their
layer's extraction time (3.7 h earlier), a file written in the run has the run's time. Not
run on the Mac: Docker Desktop runs the same Linux kernel interfaces in its VM; the
human's Mac run of `make docker test-boundary` checks it. LADO's image has `ps` (procps).

## Risks / Trade-offs

- A finding that depends on timing (a hook process alive or not) would flake the strict
  check: process places are matched by kind and place only, and the agent's own process is
  always among them, so its environment's findings are stable.
- The other session on the host costs a few seconds of the box's start.
- An image build of its own: ~3-4 minutes of one more runner per CI run.

## Migration Plan

None: tests and CI only. The ruleset still requires `ci-ok` only.

## Open Questions

None left to the build; the human's answers are in the design artifact.

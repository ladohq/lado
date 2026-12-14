Task: LAD-404

## Why

Symptom: the container test
`tests/container/test_toolchains.py::test_an_older_openspec_through_mise_does_not_shadow_the_images`
is red on both architectures (jobs "container (amd64, 1)" and "container (arm64, 1)"), so
`ci-ok` is red on every pull request: PR #447 (LAD-403), run 49335773655, archive commit
e1243690; a rerun fails the same way. Main was green on 2026-12-14 at 10:29 UTC (run
49265438810), before the cause appeared; its next push would be red too.

The test's first line fails:

```
$ mise use -g npm:@fission-ai/openspec@1.14.0
mise ERROR Failed to install npm:@fission-ai/openspec@1.14.0: aube install failed: failed to resolve dependencies
  caused by: trust downgrade for fastq@1.20.4 (trustPolicy=no-downgrade): earlier published version 1.20.0 had trusted publisher but this version has no trust evidence
```

Cause: not a defect of LADO or of its image. openspec 1.14.0 pulls `fastq` transitively
(through `fast-glob`), in a range that now resolves to `fastq@1.20.4`, published to npm on
2026-12-14 at 15:24 UTC. mise 2026.11.9 (the image's pin) installs npm tools with aube,
whose trust policy `no-downgrade` refuses a release with no provenance when an earlier
release had a trusted publisher. 1.20.3 was published by GitHub Actions through npm's
trusted publishing, with provenance; 1.20.4 was published by hand by the maintainer
(`matteo.collina`), without it. The refusal is mise's supply-chain check working as meant.

Reproduced outside the image with the same mise 2026.11.9 on a clean data, cache and config
folder: `mise install npm:@fission-ai/openspec@1.14.0` exits 1 with the message above.

The release checked by hand, as mise's message asks before any exclusion: `fastq@1.20.4`'s
`gitHead` (f207b787) is the commit of the repository's tag `v1.20.4`
(github.com/mcollina/fastq), its dependencies are those of 1.20.3 (`reusify ^1.0.4`), and
its publisher is the package's maintainer. Nothing points to a tampered release; a manual
publish is the likely reason the provenance is missing. No newer release exists at the time
of writing (npm's latest is 1.20.4).

Options weighed:

- A (taken): the test's `mise use -g` names an exclusion for this one release and this one
  tool, `npm:@fission-ai/openspec[trust_policy_excludes=fastq@1.20.4]@1.14.0`, the
  narrowest form mise's message offers. Every other package of the install, and every other
  release of `fastq`, stays checked. Tried by hand: with it the install exits 0 and
  `mise exec -- openspec --version` answers `1.14.0`; mise writes the exclusion into the
  container's `~/.config/mise/config.toml` beside the version. Long-term cost: one line; the
  test goes red again only if another package of openspec 1.14.0's tree publishes a
  release without provenance after one with it, and is fixed the same way after the same
  check; once `fastq` publishes a trusted newer release the exclusion has no effect and may be
  dropped.
- B: `npm.shell_out=true` for the test's install, so mise uses the npm CLI and skips the
  check. Never red for this reason again, but it switches the trust check off for every
  package of that install, against the task's aim. Rejected.
- C: an exclusion or `npm.shell_out` in the image's `docker/mise.toml`. It would weaken the
  check for every user of the image, for a test's sake. Rejected.
- D: wait for a trusted `fastq` release. CI stays red and PR #447 blocked for an unknown
  time. Rejected.

## What Changes

- `tests/container/test_toolchains.py`,
  `test_an_older_openspec_through_mise_does_not_shadow_the_images`: the `mise use -g`
  command names the tool option `trust_policy_excludes=fastq@1.20.4`; a short comment says
  why (the release was published without provenance after a trusted one, checked by hand
  against its tag) and that the exclusion is this release's alone. The test's assertions
  are unchanged.
- No spec delta: the living spec `container`'s scenario "An older openspec through mise"
  speaks of `mise use -g npm:@fission-ai/openspec@<older>` and the image's pin winning,
  which stays true; how the test passes mise's trust check is the test's detail.
- LADO's image is unchanged: its openspec is installed with `npm install -g`, which has no
  such check, and `docker/mise.toml` keeps mise's trust policy as mise sets it. So no
  CHANGELOG.md line, no version bump of its own (tests only), no API, schema, MCP, CLI or UI
  change.

## Scope

- The one line (and its comment) of the test above.

## Out of scope

- `docker/mise.toml` and `docker/Dockerfile` (option C): the users' image keeps mise's
  check; a user whose `mise use -g npm:...` meets the same refusal sees mise's own
  explanation and decides for themselves.
- A later release without provenance in another package: handled when it shows, the same
  way, after the same check; a rule for it now would be a guess.
- Dropping the exclusion once a trusted `fastq` release appears: harmless while it stays;
  BACKLOG material, not this hotfix.
- `docs/epics/`: not touched.

## Acceptance criteria

- AC-1: without the change, the test's install fails with the trust-downgrade message for
  `fastq@1.20.4` (CI run 49335773655, both container cells; and by hand with mise
  2026.11.9 on a clean home). The build report quotes the command and its output.
- AC-2: with the change, `mise use -g` installs openspec 1.14.0 and the test's assertions
  hold: `mise exec -- openspec --version` answers `1.14.0`, and `openspec --version` in
  `/projects` and `/home/lado` answers the image's pin.
- AC-3: the exclusion names exactly `fastq@1.20.4` and only this test's tool; no file of
  `docker/` changes.
- AC-4: `make lint` and `openspec validate older-openspec-trust-exclusion --strict` pass;
  the pull request's CI is green, both container cells and `ci-ok` included.

## Impact

- `tests/container/test_toolchains.py`.
- Users: nothing changes.

## Decisions for the record

- Scale hotfix: a red CI with a clear symptom and cause; review by precision.
- Fix in the test, not in the image: the refusal is the users' protection and stays theirs.
- The narrowest exclusion (`<package>@<version>` on the one tool) over `npm.shell_out`, which
  drops the check for the whole install.
- Exclusion given on the `mise use -g` line as a tool option rather than by writing a config
  file first: one command, as an agent would run it; checked by hand that mise keeps the
  option in the config it writes.
- No new test: the existing container test is the regression check; the trust check itself
  is mise's, not LADO's.
- Container layer stays: the test needs the image and its mise.
- Neutral core: no provider involved.
- Local run of `make test-container` is optional for the developer (it needs Docker and the
  image); the container cells of the pull request's CI are the proof, on both architectures.

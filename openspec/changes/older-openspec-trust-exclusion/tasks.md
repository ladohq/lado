## 1. The test

- [ ] 1.1 `tests/container/test_toolchains.py`,
  `test_an_older_openspec_through_mise_does_not_shadow_the_images`: the install becomes
  `mise use -g 'npm:@fission-ai/openspec[trust_policy_excludes=fastq@1.20.4]@1.14.0'`
  (quoted for the login shell), with a short comment above it: `fastq@1.20.4` came out
  without provenance after trusted releases, mise's trust policy refuses it, the release
  was checked against its tag, and only this release is excluded, only for this tool
  (AC-2, AC-3).
- [ ] 1.2 By hand, before and after, with mise 2026.11.9 and `MISE_DATA_DIR`,
  `MISE_CACHE_DIR`, `MISE_CONFIG_DIR` in fresh folders under `$TMPDIR`: the old command
  fails with the trust-downgrade message, the new one exits 0 and `mise exec -- openspec
  --version` answers `1.14.0`. Quote both in the build report with CI run 49335773655
  (AC-1, AC-2).

## 2. Checks

- [ ] 2.1 `make lint` passes (AC-4).
- [ ] 2.2 `openspec validate older-openspec-trust-exclusion --strict` and the trial archive
  with `--skip-specs` (settings, Checks) pass (AC-4).
- [ ] 2.3 The pull request's description names the cause and the hand check of the
  release; CI green, both container cells and `ci-ok` included (AC-4).

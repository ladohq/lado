## 1. Red first

- [ ] 1.1 The unit test in `tests/test_server.py` (design D3): "another server" binds
  `first` with `SO_REUSEADDR` and starts listening on it right after `bind`'s own bind of
  `first` and before its `listen` (a wrapper of `server_run._bound`);
  `server_run.bind("127.0.0.1", None, first=first, last=first + 10)` listens on a port
  above `first`, and the same order with `server_run.bind("127.0.0.1", first)` raises
  `port <first> is busy`. Check: red on
  `main`'s code on Linux (`OSError: [Errno 98]` from `listen`); command and output in the
  build report.

## 2. A port busy at listen moves on

- [ ] 2.1 `server_run.bind`: EADDRINUSE from `listen` closes the socket and is taken as a
  busy port (design D1); its docstring says so. Check: 1.1 green; the existing port tests
  of `tests/test_server.py` unchanged and green.

## 3. Docs and the regression run

- [ ] 3.1 `docs/design/ui.md`, the port line: a port busy at bind or at listen moves on;
  CHANGELOG.md under `## 0.52.0 (unreleased)`, Fixed: two LADO servers started at the
  same moment no longer make one of them end with "Address already in use". Check: read
  against the code.
- [ ] 3.2 The regression run: `make lint`, `make test`, `openspec validate
  server-port-race --strict` and the trial archive. Check: the numbers in the build report.

# LAD-401 reliable-test-waits: review report

Pull request #465 `fix/lad-401-reliable-test-waits` → `main`. Scale: tweak. Head
reviewed: `138b1da9`. Group 5 of the flake review, test-only: seven tests now wait for
the state the code promises, or measure what the code decides, instead of one look or a
threshold held to the machine's load (LAD-401, LAD-393, LAD-407, LAD-409, LAD-410,
LAD-414, LAD-396). LAD-415's cause was found in the component (`CliDefault`'s `Picker`),
so its test is unchanged and it becomes a task of its own. Nothing in `src/` changed.

## Rounds

1. Local, precision over `origin/main..138b1da9`, each item read against the product
   code it relies on (`hooks._wait_for_mcp`, `server/run.KEEP_EVERY`,
   `agent_helpers.settled`, `raw()`/`_headers`, the guide's mark), and the spec check
   against proposal and tasks: F1. External round 1 (Claude Code GitHub Action, read all
   test files and `BACKLOG.md`, not the openspec files): F2-F5.

External rounds used: 1 of 1. Result: converged; CI on `138b1da9` green (39/39,
`ci-ok`).

## Findings

- Confirmed, declined:
  - F1 (minor): `proposal.md` gives LAD-414's design-time cause (Esc before the card
    holds the focus); the real flake was the reload before the answer to the guide's
    `complete` mark, recorded in `tasks.md` 2.6 and the pull request's description.
  - F2 (minor): LAD-393 does not bound how fast the answer comes back after the wait
    returned; by design, the `MCP_READY_TIMEOUT/4` bound catches a wait not cut, and a
    tighter one would bring the load flake back.
- Refuted: F3 (an `ECONNRESET` on the later read: an AF_UNIX stream returns queued data
  before the error, and the 413 answer is written before the close), F5 (the guide's mark
  is matched with both quotes, so `"completed"` does not match).
- Unverifiable, residual: F4 (a server write later than 1.5 s after the previous one
  would fail LAD-407's test as a flake, never pass it falsely; none known).

## Checks

By the reviewer on `138b1da9`: `make lint` green; `openspec validate reliable-test-waits
--strict` green; `make test-js` green; `tests/test_agent_socket.py` 294 passed; the three
changed integration tests with `-m integration -n0`, 3 passed in each mode; the LAD-414
test with `-m ui`, 1 passed. The developer's repeats under load and probes are from the
build report, not rerun. CI ran the full suites, smoke and container, green.

## Residual risk

- F4 above.
- LAD-415's race in the component stays until its own task.
- Three socket-test load flakes recorded in `BACKLOG.md`.
- No change to `providers/`, `hooks.py`, `mcp_server.py`, `runtime.py`, `agent_env.py` or
  `tests/live/`; live tests not needed.

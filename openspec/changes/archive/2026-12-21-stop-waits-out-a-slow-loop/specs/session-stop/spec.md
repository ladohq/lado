## MODIFIED Requirements

### Requirement: A stop returns after the session's loop has ended

`lado stop <session>`, `lado stop --all` and the UI's Stop SHALL return only after the loop of
each session they stop (a `lado loop`, or a thread of `lado server`) has ended. Else, after
three loop intervals plus the database's lock wait (10 s; for `--all` once for all its
sessions), the session SHALL stay stopped and the stop SHALL fail with exit 1 and a line naming
the loop's lock and `loop.log` (with `--all` among the failures it names, after the other
sessions are stopped).

#### Scenario: The home deleted right after the stop
- **WHEN** session `s` runs, `lado stop s` returns, and LADO_HOME is deleted at once
- **THEN** after several loop intervals LADO_HOME, `lado.db` and `loop.log` do not exist

#### Scenario: Stop and start in a row
- **WHEN** `lado stop s && lado start s` runs on a running session `s`
- **THEN** `loop.log` says the first loop ended before the second started, and exactly one
  loop of `s` runs, the one started by the start

#### Scenario: A loop that does not end
- **WHEN** the lock `LADO_HOME/loop/s.lock` stays held after `lado stop s` marked `s` stopped
- **THEN** `lado stop s` exits 1 with `session "s" is stopped, but its loop did not end
  (LADO_HOME/loop/s.lock is held); see <LADO_HOME>/loop.log`, and `lado ls` shows `s` stopped

#### Scenario: A loop slowed down by a busy machine
- **WHEN** the loop of session `s` gets no CPU for longer than three loop intervals while
  `lado stop s` waits for it, and then goes on
- **THEN** `lado stop s` returns without an error once the loop has ended at its next pass

#### Scenario: A stop in server mode
- **WHEN** `lado stop s` runs on a `server`-mode session `s` whose passes run in the server
- **THEN** it returns after the server's thread of `s` has ended and let go of its lock,
  and the server goes on serving

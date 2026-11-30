## ADDED Requirements

### Requirement: The smoke gives a CLI's login status a minute

Every smoke test SHALL give a CLI's login status command 60 s (`base.LOGIN_TIMEOUT`) instead
of the users' 10 s, and SHALL still fail when a login it expects is read as `unknown`.

#### Scenario: A slow status command on a loaded runner

- **WHEN** `kilo auth list` takes 20 s in the cell `smoke macos-latest kilo`
- **THEN** `test_each_clis_login_is_read_from_its_own_command[kilo]` reads the login as `yes`
  and passes

#### Scenario: A status command that never answers

- **WHEN** `kilo auth list` does not answer within 60 s in that test
- **THEN** the login is `unknown` with "`kilo auth list` timed out after 60 s", and the test
  fails

#### Scenario: Users keep their limit

- **WHEN** LADO reads a CLI's login outside the tests
- **THEN** the CLI's status command has 10 s, as before

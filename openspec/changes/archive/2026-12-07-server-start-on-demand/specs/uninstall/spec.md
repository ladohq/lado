## ADDED Requirements

### Requirement: No server starts while the uninstall runs

After it stopped the UI server, `lado uninstall` SHALL hold the server's lock to its end, so
a hook of an agent being stopped starts no server of the home it deletes.

#### Scenario: A session-end hook in server mode
- **WHEN** agents in `server` mode run their session-end hook as the uninstall stops their
  session
- **THEN** no `lado server` of this `LADO_HOME` runs after the uninstall, and `LADO_HOME`
  does not exist

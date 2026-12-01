## MODIFIED Requirements

### Requirement: The image's home is closed to other users

At every start, as the image's user and before it runs the command, the entrypoint SHALL set
lado's home, `$HOME` (`/home/lado` in the image), to mode `700`; when that fails, it SHALL
print a warning `lado: warning: could not close <home> to other users` to `docker logs` and
go on. LADO's own start closes `~/.lado`; `lado.db`, once made, is `600` (capability
lado-folder).

#### Scenario: A new container
- **WHEN** a container of LADO's image has started its server on a new home volume and
  `lado ls` ran in it
- **THEN** `stat` gives `700` for `/home/lado` and for `/home/lado/.lado`, and `600` for
  `/home/lado/.lado/lado.db`, and `lado doctor` has `[ok  ] LADO's folder:`

#### Scenario: An old home volume
- **WHEN** the home volume of an older image has `/home/lado` at `755`
- **THEN** after the new image's start it is `700`

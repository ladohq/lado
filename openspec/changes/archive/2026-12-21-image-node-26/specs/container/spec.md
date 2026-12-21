## MODIFIED Requirements

### Requirement: The image's profile sets the container, the PATH and the tools' settings

The image SHALL set in `/etc/profile.d/lado.sh`: `LADO_CONTAINER=1`, the programs'
folders first on `PATH` (`/opt/uv/bin`, `/opt/agents/bin`, `/opt/tools/bin`), then the
system's, then `~/.local/bin` and mise's shims folder (`~/.local/share/mise/shims`), and
last the image's fallbacks (`/opt/fallback/bin`), npm's global prefix `$HOME/.local`,
`CLAUDE_CONFIG_DIR=$HOME/.claude` and Claude Code's update check off, and mise's trusted
folder set to the container's `LADO_REPOS`.

#### Scenario: The image's Node stays first

- **WHEN** Node 20 is installed through mise as the container's default
  (`mise use -g node@20`) and a login shell in a repository runs `node --version`
- **THEN** it answers with Node 26, the image's, and `mise exec node@20 -- node --version`
  answers with Node 20

### Requirement: The image carries the four agent CLIs at their tested versions

The image SHALL install Claude Code, Codex CLI, OpenCode and Kilo CLI, each by the npm
package and at the version `scripts/smoke_ci.py`'s `PINS` gives it (its provider's
`TESTED_VERSION`) as the default of its own build argument, and no other agent CLI, with
Node.js 26 and npm on the agents' `PATH`; a unit test SHALL keep each default the same as
its pin and the image's CLIs the same as `PINS`' providers. Its base images SHALL be pinned
by digest, and Dependabot SHALL update them.

#### Scenario: A pin moves
- **WHEN** `PINS["kilo"]` changes and `docker/Dockerfile`'s default for Kilo does not
- **THEN** the unit tests fail and name both versions

#### Scenario: A provider is added to PINS
- **WHEN** `PINS` gets a fifth provider and the Dockerfile does not install it
- **THEN** the unit tests fail and name it

#### Scenario: An unpinned base image
- **WHEN** a `FROM` or `COPY --from` of `docker/Dockerfile` names an image without
  `@sha256:`
- **THEN** the unit tests fail and name its line

#### Scenario: lado doctor sees the four
- **WHEN** a container of the image runs `lado doctor`, on amd64 and on arm64
- **THEN** Claude Code, Codex CLI, OpenCode and Kilo CLI are each `ok` at their pin

#### Scenario: An agent runs npx
- **WHEN** an agent's login shell in a container of the image runs `node --version` and
  `npx --version`
- **THEN** both answer, Node with major version 26

## ADDED Requirements

### Requirement: The image's Node major has one source

The `node` stage of `docker/Dockerfile` SHALL be the one source of the image's Node major:
the container tests SHALL read it from there, and a unit test SHALL keep every text that
names the image's Node at that major.

#### Scenario: A text names another Node
- **WHEN** the container note the agents of the image get, `docker/profile.sh`,
  `docker/mise.toml`, `docs/install.md`, `docs/design/modules.md` or `docs/testing.md`
  names the image's Node with a major other than the one of `docker/Dockerfile`'s `node`
  stage
- **THEN** the unit tests fail and name the file and its line

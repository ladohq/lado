Prototype for LAD-339. Never merged.

A throwaway prototype of the Agent API: `lado server` serves the server half of the hooks
and of `lado mcp` (`lado.agent_api`) on a Unix socket, the client half (`lado.agent_client`,
the front of `lado mcp`) calls it there instead of in its own process, and each agent (the
integration tests' fake agent, no model) runs in a plain Docker container with only the
socket mounted, no LADO_HOME. A supervisor spawns a worker, the worker commits and reports
back with a message, the supervisor merges the worker's branch and finishes it.
`prototype/run.sh` does all of it and prints the latencies.

## What is in it

- `src/lado/agent_api_server.py`: the Agent API in `lado server` (HTTP/1.1 + JSON on
  `LADO_HOME/agent-api.sock`, and a TCP port when `LADO_AGENT_API_TCP` is set); the MCP
  server's lines go over one upgraded connection per `lado mcp`.
- `src/lado/agent_client.py`, `src/lado/mcp_stdio.py`: with `LADO_AGENT_API` set, the calls
  and the MCP stream go to the socket.
- `src/lado/proto_container.py` (+ a hook in `runtime._command`): with
  `LADO_HOME/proto-container.json`, the agent's window runs `docker run` instead of its CLI.
- `prototype/`: `run.sh` (the scenario), `drive.py` (the session's steps), `bench.py`
  (latencies), `outage.py` (the server stopped under a running session), `Dockerfile`,
  `entry.sh`, `fake_docker.py` (`docker run` played without Docker), `lado_proto.py` (`lado`
  with the fake agents registered).

## Run it on a Mac with Docker

Needs: Docker Desktop running, `tmux`, `uv`, `git`. Nothing is installed by the script.

1. A separate clone (not your working copy), on this branch:

   ```bash
   git clone https://github.com/ladohq/lado.git ~/lado-proto-339
   cd ~/lado-proto-339
   git switch prototype/lad-339-agent-api
   uv sync
   ```

2. A clean environment in this terminal. List the names only (the values may be keys), then
   unset them (the script unsets them for its own run too and prints their names):

   ```bash
   env | grep -E 'LADO_|OPENROUTER|ANTHROPIC|CLAUDE_CODE' | cut -d= -f1
   unset $(env | grep -E '^(LADO_|OPENROUTER|ANTHROPIC|CLAUDE_CODE)' | cut -d= -f1)
   ```

3. Run it:

   ```bash
   prototype/run.sh 2>&1 | tee proto-run.log
   ```

   It makes one new folder `/tmp/lado-proto.XXXXXX` (printed first) with a trial
   `LADO_HOME`, a trial repository whose commits are by `LADO Prototype
   <prototype@lado.invalid>` (its own local git config), and the logs; its own tmux socket
   `lado-proto-<pid>`; the UI server on a free port of 127.0.0.1, the Agent API's TCP port
   on 127.0.0.1:18766 (`API_PORT=...` to change it); the Docker image `lado-proto:lad-339`
   and containers labelled `lado-proto=lad-339`.

   Then, optionally, each on its own:

   ```bash
   OUTAGE=1 prototype/run.sh 2>&1 | tee proto-outage.log   # the server stopped and restarted
   PROTO_API=tcp prototype/run.sh 2>&1 | tee proto-tcp.log  # the agents over TCP, not the socket
   ```

4. Expected: the image builds; `Agent API reached in N ms (unix:/run/lado/agent-api.sock)`
   (or, when Docker Desktop does not pass the socket through, a line saying so and the TCP
   address instead: that is a finding, not a failure); the latency lines; the scenario's
   steps with their times; `the worker's commit is on main: <sha> Worker commit of the
   prototype`; `PROTOTYPE RUN OK`; then `cleanup:` and `done (exit 0)`. Send
   `proto-run.log` (and the optional logs) back: they hold no keys.

5. Cleanup. The script removes, on any exit (also Ctrl-C or a failure), its folder, its
   tmux server and socket file, the LADO server it started, the containers with its label,
   the image `lado-proto:lad-339`, and `python:3.12-slim` if this run pulled it. It does
   not prune Docker's build cache (only a global `docker builder prune` could, which it never
   runs): compare the two `docker system df` tables it prints before and after. Check, then
   remove the clone:

   ```bash
   docker ps -a --filter label=lado-proto=lad-339      # nothing
   docker image ls lado-proto                          # nothing
   ls -d /tmp/lado-proto.* /private/tmp/tmux-$(id -u)/lado-proto-* 2>/dev/null   # nothing
   cd ~ && rm -rf ~/lado-proto-339
   ```

Without Docker (what was run in LADO's container): `MODE=host prototype/run.sh` (agents on
the host through the socket) and `MODE=fakedocker prototype/run.sh` (the agents' `docker
run` command lines played on the host by `prototype/fake_docker.py`).

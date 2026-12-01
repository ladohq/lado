#!/usr/bin/env bash
# PROTOTYPE (LAD-339, never merged): the Agent API end to end.
#
#   prototype/run.sh                  agents in Docker containers (needs Docker)
#   MODE=host prototype/run.sh        agents on this machine, through the socket (no Docker)
#   MODE=fakedocker prototype/run.sh  the containers' `docker run` played on this machine by
#                                     prototype/fake_docker.py (no Docker)
#   PROTO_API=tcp                     the agents use the TCP port, not the socket
#   OUTAGE=1                          then stop the server under a running session and
#                                     start it again (prototype/outage.py)
#
# Everything goes into one new folder (printed first): LADO_HOME, the trial repository,
# logs. Its own tmux socket and port; the Docker image and containers carry the label
# lado-proto=lad-339. On exit (also Ctrl-C or a failure) it stops what it started and
# removes the folder, the containers and the image (KEEP=1 keeps the folder and the image).
set -euo pipefail

MODE="${MODE:-docker}"
PORT="${PORT:-0}"              # the UI server's port (0: a free one), 127.0.0.1 only
API_PORT="${API_PORT:-18766}"  # the Agent API's TCP port, used when the socket cannot be
IMAGE="lado-proto:lad-339"
BASE="python:3.12-slim"         # prototype/Dockerfile's FROM
LABEL="lado-proto=lad-339"
SESSION="proto"
CLONE="$(cd "$(dirname "$0")/.." && pwd)"

# Nothing of the caller's LADO or agent logins: names only, never values.
leftover="$(env | grep -E '^(LADO_|OPENROUTER|ANTHROPIC|CLAUDE_CODE)' | cut -d= -f1 || true)"
if [ -n "$leftover" ]; then
  echo "unset for this run: $(echo $leftover)"
  for name in $leftover; do unset "$name"; done
fi

WORK="$(mktemp -d "${PROTO_TMP:-/tmp}/lado-proto.XXXXXX")"
WORK="$(cd "$WORK" && pwd -P)"  # /tmp is /private/tmp on macOS
export PROTO_WORK="$WORK"
export LADO_HOME="$WORK/home"
export LADO_TMUX_SOCKET="lado-proto-$$"
export LADO_AGENT_ENV=inherit   # agents get this script's environment, not a login shell's
export LADO_NO_UPDATE_CHECK=1 LADO_TELEMETRY=0 LADO_GUIDE=0
mkdir -p "$LADO_HOME" "$WORK/agent-home"
REPO="$WORK/repo"
PY="$CLONE/.venv/bin/python"
LADO=("$PY" "$CLONE/prototype/lado_proto.py")
case "$MODE" in
  docker) DOCKER=docker ;;
  fakedocker) DOCKER="$CLONE/prototype/fake_docker.py" ;;
  host) DOCKER="" ;;
  *) echo "MODE is docker, fakedocker or host"; exit 1 ;;
esac
echo "mode: $MODE; folder: $WORK; tmux socket: $LADO_TMUX_SOCKET; port: $PORT"

SERVER_PID=""
cleanup() {
  code=$?
  set +e
  echo "cleanup:"
  if [ -n "$SERVER_PID" ]; then
    LADO_AGENT_API= "${LADO[@]}" stop --all >/dev/null 2>&1
    kill "$SERVER_PID" 2>/dev/null; wait "$SERVER_PID" 2>/dev/null
  fi
  tmux_socket="${TMUX_TMPDIR:-/tmp}/tmux-$(id -u)/$LADO_TMUX_SOCKET"
  tmux -L "$LADO_TMUX_SOCKET" kill-server 2>/dev/null
  rm -f "$tmux_socket"  # tmux leaves its socket file behind
  if [ "$MODE" = docker ]; then
    left="$(docker ps -aq --filter "label=$LABEL")"
    [ -n "$left" ] && docker rm -f $left >/dev/null && echo "  removed containers: $left"
    if [ "${KEEP:-0}" != 1 ]; then
      docker image rm -f "$IMAGE" >/dev/null 2>&1 && echo "  removed the image $IMAGE"
      if [ "${BASE_PULLED:-0}" = 1 ]; then
        docker image rm "$BASE" >/dev/null 2>&1 && echo "  removed $BASE, pulled by this run"
      fi
    fi
    echo "  Docker's disk use now (the build cache is not pruned: that is global):"
    docker system df | sed 's/^/    /'
  fi
  if [ "${KEEP:-0}" = 1 ]; then echo "  kept $WORK"; else rm -rf "$WORK"; fi
  echo "  done (exit $code)"
  exit $code
}
trap cleanup EXIT INT TERM

[ -x "$PY" ] || { echo "no $PY: run 'uv sync' in $CLONE first"; exit 1; }
command -v tmux >/dev/null || { echo "tmux is needed"; exit 1; }

# The trial repository, with its own commit author.
git init -q -b main "$REPO"
git -C "$REPO" config user.name "LADO Prototype"
git -C "$REPO" config user.email "prototype@lado.invalid"
echo "trial" > "$REPO/README.md"
git -C "$REPO" add README.md && git -C "$REPO" commit -q -m "Trial repository"

if [ "$MODE" = docker ]; then
  command -v docker >/dev/null || { echo "docker is needed (or MODE=host)"; exit 1; }
fi
if [ -n "$DOCKER" ]; then
  export LADO_AGENT_API_TCP="127.0.0.1:$API_PORT"
fi
if [ "$MODE" = docker ]; then
  echo "Docker's disk use before the run:"
  docker system df | sed 's/^/  /'
  docker image inspect "$BASE" >/dev/null 2>&1 || BASE_PULLED=1
  t0=$(date +%s)
  docker build -q -t "$IMAGE" --label "$LABEL" -f "$CLONE/prototype/Dockerfile" "$CLONE" >/dev/null
  echo "image built in $(( $(date +%s) - t0 )) s"
fi

"${LADO[@]}" server --port "$PORT" >"$WORK/server.log" 2>&1 &
SERVER_PID=$!
for _ in $(seq 100); do [ -S "$LADO_HOME/agent-api.sock" ] && break; sleep 0.1; done
[ -S "$LADO_HOME/agent-api.sock" ] || { cat "$WORK/server.log"; echo "no Agent API socket"; exit 1; }
grep "Agent API" "$WORK/server.log"

if [ -n "$DOCKER" ]; then
  # Can a container reach the socket of the host? Docker Desktop may not pass it through.
  TCP_HOST=host.docker.internal; [ "$MODE" = fakedocker ] && TCP_HOST=127.0.0.1
  if [ "${PROTO_API:-unix}" = unix ] && "$DOCKER" run --rm --label "$LABEL" \
      -v "$LADO_HOME/agent-api.sock:/run/lado/agent-api.sock" \
      -e LADO_AGENT_API=unix:/run/lado/agent-api.sock "$IMAGE" \
      python /opt/lado/prototype/bench.py health; then
    API=unix
  else
    echo "the container does not use the Unix socket; trying TCP through $TCP_HOST"
    API="tcp:$TCP_HOST:$API_PORT"
    "$DOCKER" run --rm --label "$LABEL" --add-host host.docker.internal:host-gateway \
      -e LADO_AGENT_API="$API" "$IMAGE" python /opt/lado/prototype/bench.py health
  fi
  IMAGE_JSON="\"$IMAGE\""
else
  API=unix
  IMAGE_JSON=null
fi
mkdir -p "$LADO_HOME/fake-agents"
cat >"$LADO_HOME/proto-container.json" <<EOF
{"image": $IMAGE_JSON, "api": "$API", "agents": "all", "docker": "$DOCKER",
 "mounts": ["$CLONE/tests", "$LADO_HOME/fake-agents"], "agent_home": "$WORK/agent-home"}
EOF
echo "agents reach the Agent API by: $API"

echo "latency of one call (client in a fresh process, the call, its end):"
if [ -n "$DOCKER" ]; then
  BENCH_API="unix:/run/lado/agent-api.sock"; [ "$API" = unix ] || BENCH_API="$API"
  "$DOCKER" run --rm --label "$LABEL" --add-host host.docker.internal:host-gateway \
    -v "$LADO_HOME/agent-api.sock:/run/lado/agent-api.sock" \
    -e LADO_AGENT_API="$BENCH_API" "$IMAGE" python /opt/lado/prototype/bench.py all
else
  LADO_AGENT_API="unix:$LADO_HOME/agent-api.sock" "$PY" "$CLONE/prototype/bench.py" all
fi

"$PY" "$CLONE/prototype/bench.py" inprocess

"$PY" "$CLONE/prototype/drive.py" "$REPO" "$SESSION"

echo "lado mcp's first answers, for the running supervisor (a token of its launch):"
read -r B_SESSION B_AGENT B_INSTANCE B_TOKEN < <("$PY" -c '
import sys; from lado import agent_token, state
me = state.get_agent(sys.argv[1], "supervisor")
print(me.session, me.name, me.instance, agent_token.mint(me.session, me.name, me.instance))
' "$SESSION")
(
  export LADO_SESSION="$B_SESSION" LADO_AGENT="$B_AGENT" LADO_INSTANCE="$B_INSTANCE"
  export LADO_AGENT_TOKEN="$B_TOKEN"
  "$PY" "$CLONE/prototype/bench.py" mcp
  if [ -n "$DOCKER" ]; then
    "$DOCKER" run --rm --label "$LABEL" --add-host host.docker.internal:host-gateway \
      -v "$LADO_HOME/agent-api.sock:/run/lado/agent-api.sock" -e LADO_AGENT_API="$BENCH_API" \
      -e LADO_SESSION -e LADO_AGENT -e LADO_INSTANCE -e LADO_AGENT_TOKEN \
      "$IMAGE" python /opt/lado/prototype/bench.py mcp
  else
    mkdir -p "$WORK/bench-home"
    sock="$LADO_HOME/agent-api.sock"
    HOME="$WORK/bench-home" LADO_AGENT_API="unix:$sock" LADO_HOME= \
      "$PY" "$CLONE/prototype/bench.py" mcp
  fi
)

if [ "${OUTAGE:-0}" = 1 ]; then
  git clone -q "$REPO" "$WORK/repo2"
  "$PY" "$CLONE/prototype/outage.py" "$WORK/repo2" outage "$SERVER_PID" | tee "$WORK/outage.log"
  SERVER_PID="$(sed -n 's/^OUTAGE SERVER //p' "$WORK/outage.log")"
fi

echo "the Agent API's own time per call (server side, ms):"
"$PY" "$CLONE/prototype/bench.py" server-log "$LADO_HOME/agent-api.log"
echo "written without LADO_HOME by the agents' side:"
case "$MODE" in
  docker) echo "  (inside the containers, gone with them; see the findings)" ;;
  fakedocker) (cd "$WORK" && find . -path './container-home-*' -mindepth 2 -maxdepth 3 \
                 | sed 's/^/  /') || true ;;
  host) (cd "$WORK/agent-home" && find . -mindepth 1 -maxdepth 2 | sed 's/^/  /') || true ;;
esac
echo "hooks.log and the error journal of the server's LADO_HOME:"
for f in hooks.log errors.jsonl; do
  [ -f "$LADO_HOME/$f" ] && sed 's/^/  /' "$LADO_HOME/$f" | tail -20
done
echo "PROTOTYPE RUN OK"
